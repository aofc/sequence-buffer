"""sequence-buffer : des tampons de séquences pour lire un flux caractère par caractère (jetons d'un LLM, texte, SSML,
JSON) et y reconnaître des séquences délimitées, imbriquées, au fil de l'eau.

    SequenceBuffer              une séquence entre un début et une fin (`<<` … `>>`, `*`, `##` … `##`)
    SequenceBufferString        une chaîne entre guillemets, échappements compris
    SequenceBufferRegex         une séquence reconnue par une expression régulière
    SequenceBufferList          plusieurs sortes de séquences à la fois, imbriquées (une pile)
    ReverseSequenceBufferList   la même, lue à l'envers
    JsonParser                  du JSON lu au fil du flux, réparé quand il est incomplet

Le SSML : `sequence_buffer.ssml`.

SPDX-License-Identifier: MPL-2.0
"""
import json
import re

class SequenceBuffer:
    def __init__(self, start_seq: str, end_seq: str = "", include_markers=False,
                 max_chars=2048, is_subbuffer=False, greedy=False):
        self.start_seq = str(start_seq)
        self.end_seq = str(end_seq) if end_seq else []
        self.include_markers = include_markers
        self.max_chars = max_chars
        self.is_subbuffer = is_subbuffer
        self.greedy = greedy

        self.main_buffer = []
        self._complete = False
        self._entry_complete = False
        self._exit_complete = False
        self._entry_started = False
        self._exit_started = False
        self._rejected_input = ""
        self._rejected = []

        self._entry_index = 0
        self._exit_index = 0

        self._single_marker_mode = (
            len(self.start_seq) == 1 and (self.end_seq == [])
        )
        self._paired_marker_mode = (
            len(self.start_seq) == 1 and self.start_seq == self.end_seq
        )

        self.entry_buffer = []
        self.exit_buffer = []
        self.main_buffer = []
        
        # Accumulateur pour regrouper les caractères en tokens
        self._pending_content = ""

        # Streaming state
        self._stream_index = 0
        self._stream_phase = "entry" if include_markers else "content"

    def update(self, token: str):
        if isinstance(token, SequenceBuffer):
            self._flush_pending()
            self.main_buffer.append(token)
            return self.get_status()
        elif isinstance(token, list):
            for item in token:
                self.update(item)
            return self.get_status()
        elif isinstance(token, str):
            for char in token:
                if self._get_content_length() < self.max_chars:
                    if self.pre_update(char):
                        continue
                    self.process_char(char)
                    self.post_update(char)
                else:
                    self._rejected_input += char
                    continue

        # Flush le contenu accumulé à la fin du token
        self._flush_pending()

        if self._rejected_input:
            self._rejected.append(self._rejected_input)
            self._rejected_input = ""

        return self.get_status()

    def _flush_pending(self):
        """Flush le contenu accumulé dans main_buffer comme un token complet."""
        if self._pending_content:
            self.main_buffer.append(self._pending_content)
            self._pending_content = ""

    def _get_content_length(self):
        """Retourne la longueur totale du contenu (pending + main_buffer)."""
        total = len(self._pending_content)
        for item in self.main_buffer:
            if isinstance(item, str):
                total += len(item)
            else:
                total += len(str(item))
        return total

    def pre_update(self, char: str) -> bool:
        return False

    def process_char(self, char: str):
        if self._get_content_length() < self.max_chars:
            if self._exit_complete and not self._complete and self.greedy:
                if "".join(self.exit_buffer[1:] + [char]) == self.end_seq:
                    self._pending_content += self.exit_buffer.pop(0)
                    self.exit_buffer.append(char)
                    self._exit_index = len(self.end_seq)
                else:
                    self._flush_pending()
                    self._rejected.append(char)
                    self._complete = True
                return
            if self._entry_complete and not self._exit_started and not self._exit_complete:
                if char == self.end_seq[self._exit_index]:
                    self._flush_pending()  # Flush avant de commencer la séquence de sortie
                    self.exit_buffer.append(char)
                    self._exit_started = True
                    if len(self.exit_buffer) == len(self.end_seq):
                        self._exit_complete = True
                        self._exit_index = len(self.end_seq) - 1
                        if not self.greedy:
                            self._complete = True
                    self._exit_index += 1
                    return
                else:
                    self._pending_content += char
                    return
            if self._entry_complete and self._exit_started and not self._exit_complete:
                if char == self.end_seq[self._exit_index]:
                    self.exit_buffer.append(char)
                    if len(self.exit_buffer) == len(self.end_seq):
                        self._exit_complete = True
                        self._exit_index = len(self.end_seq) - 1
                        if not self.greedy:
                            self._complete = True
                    self._exit_index += 1
                else:
                    # Exit buffer incomplet → remettre dans pending
                    self._pending_content += "".join(self.exit_buffer)
                    self.exit_buffer = []
                    self._exit_started = False
                    self._exit_index = 0
                    self._pending_content += char
                return

            if not self._entry_started:
                if self._single_marker_mode:
                    if char == self.start_seq:
                        self._flush_pending()  # Flush avant le marqueur
                        self.entry_buffer = [char]
                        self._entry_complete = True
                        self._exit_complete = True
                        self._complete = True
                        return

                if char == self.start_seq[self._entry_index]:
                    self._flush_pending()  # Flush avant de commencer la séquence d'entrée
                    self.entry_buffer.append(char)
                    self._entry_started = True
                    if len(self.entry_buffer) == len(self.start_seq):
                        self._entry_complete = True
                        self._entry_index = len(self.start_seq) - 1
                    self._entry_index += 1
                else:
                    self._rejected.append(char)
                return

            if self._entry_started and not self._entry_complete:
                if char == self.start_seq[self._entry_index]:
                    self.entry_buffer.append(char)
                    if len(self.entry_buffer) == len(self.start_seq):
                        self._entry_complete = True
                        self._entry_index = len(self.start_seq) - 1
                    self._entry_index += 1
                else:
                    self._rejected += self.entry_buffer
                    self.entry_buffer = []
                    self._rejected.append(char)
                    self._entry_started = False
                    self._entry_index = 0
                return
        else:
            self._rejected.append(char)

    def post_update(self, char: str):
        pass

    def __str__(self):
        return self.get()

    def get(self):
        main_content = "".join(str(item) for item in self.main_buffer) + self._pending_content
        parts = [
            "".join(self.entry_buffer),
            main_content,
            "".join(self.exit_buffer)
        ]
        if self.include_markers:
            return "".join(parts)
        else:
            if self._single_marker_mode:
                return parts[0]
            else:
                return parts[1]

    def get_section(self, section: str, as_str=False):
        data = {
            "entry": self.entry_buffer,
            "main": self.main_buffer,
            "exit": self.exit_buffer
        }
        return "".join(data[section]) if as_str else data

    def get_status(self):
        data = {
            "active": self._entry_complete and not self._exit_complete,
            "complete": self._complete,
            "rejected": self._rejected,
            "content": self.get(),
            "full": self.is_full()
        }
        self._rejected = []
        return data

    def is_active(self):
        return (self.entry_buffer or self.main_buffer or self.exit_buffer) and not self.is_complete() and not self.is_full()

    def is_complete(self):
        return self._entry_complete and self._exit_complete

    def is_full(self):
        return self._get_content_length() >= self.max_chars

    def has_pending(self):
        if self._stream_phase in ("entry", "exit"):
            return True
        if self._stream_phase == "done":
            return False
        # Inclure _pending_content dans la vérification
        return self._stream_index < len(self.main_buffer) or self._pending_content

    def stream_next(self):
        # 1) Entry marker
        if self.include_markers and self._stream_phase == "entry":
            self._stream_phase = "content"
            return self.start_seq

        # 2) Content from main_buffer
        while self._stream_index < len(self.main_buffer):
            token = self.main_buffer[self._stream_index]
            if isinstance(token, SequenceBuffer):
                sub = token.stream_next()
                if sub is not None:
                    return sub
                else:
                    self._stream_index += 1
                    continue
            else:
                self._stream_index += 1
                return token

        # 2b) Content from _pending_content (pas encore flush)
        if self._pending_content:
            content = self._pending_content
            self._pending_content = ""
            return content

        # 3) Exit marker
        if self.include_markers and self._stream_phase == "content":
            self._stream_phase = "exit"
            return self.end_seq

        # 4) Done
        self._stream_phase = "done"
        return None

    def reset_stream(self):
        self._stream_index = 0
        self._stream_phase = "entry" if self.include_markers else "content"

    def flush(self):
        result = self.get()
        self.reset()
        return [result]

    def reset(self):
        self.entry_buffer = []
        self.exit_buffer = []
        self.main_buffer = []
        self._pending_content = ""
        self._entry_complete = False
        self._exit_complete = False
        self._exit_started = False
        self._exit_complete = False if not self._single_marker_mode else True
        self._complete = False
        self._entry_index = 0
        self._exit_index = 0
        self.reset_stream()

class SequenceBufferString(SequenceBuffer):
    def __init__(self, start_seq='"', end_seq='"', include_markers=True, max_chars=2048):
        super().__init__(start_seq, end_seq, include_markers, max_chars)
        self.escape_count = 0

    def pre_update(self, char: str) -> bool:
        # Intercepter les backslashes
        if char == "\\":
            self.escape_count += 1
            self._pending_content += char
            return True  # déjà traité, ne pas passer à process_char
        return False

    def post_update(self, char: str):
        # Vérifier si la fermeture est échappée
        if char == self.end_seq:
            if self.escape_count % 2 == 1:
                # fermeture échappée → annuler
                self._exit_complete = False
                self._complete = False
                self.exit_buffer = []
                self._exit_started = False
                self._exit_index = 0
                # garder le guillemet comme contenu
                self._pending_content += char
        # reset compteur si autre caractère
        if char != "\\":
            self.escape_count = 0


class SequenceBufferRegex(SequenceBuffer):
    """
    Buffer qui capture une séquence basée sur un pattern regex.
    Se complète quand un caractère ne matche plus le pattern.
    """
    def __init__(self, pattern: str, name: str = "", include_markers=True, max_chars=2048):
        # Pas de séquence de début/fin traditionnelle
        super().__init__("", "", include_markers, max_chars)
        self.pattern = pattern
        self.regex = re.compile(pattern)
        self.name = name  # Pour identifier le type (number, null, true, false, punctuation)
        self._content = ""
        self._entry_complete = True  # Toujours "entré" dès le premier caractère valide
        
    def matches(self, text: str) -> bool:
        """Vérifie si le texte complet matche le pattern."""
        return bool(self.regex.fullmatch(text))
    
    def can_start(self, char: str) -> bool:
        """Vérifie si ce caractère peut démarrer cette séquence."""
        return self.matches(char)
    
    def can_continue(self, char: str) -> bool:
        """Vérifie si ajouter ce caractère maintient un match valide."""
        return self.matches(self._content + char)
    
    def update(self, token: str):
        if isinstance(token, str):
            for char in token:
                if not self._content:
                    # Premier caractère
                    if self.can_start(char):
                        self._content += char
                    else:
                        self._rejected.append(char)
                elif not self._complete:
                    if self.can_continue(char):
                        self._content += char
                    else:
                        # Le caractère ne matche plus → séquence complète
                        self._complete = True
                        self._exit_complete = True
                        self._rejected.append(char)
                else:
                    # Déjà complet
                    self._rejected.append(char)
            
        return self.get_status()
    
    def finalize(self):
        """Force la complétion du buffer (appelé quand on sait qu'il n'y aura plus de caractères)."""
        if self._content and not self._complete:
            self._complete = True
            self._exit_complete = True
    
    def get(self):
        return self._content
    
    def __str__(self):
        return self._content
    
    def is_complete(self):
        return self._complete
    
    def is_active(self):
        return bool(self._content) and not self._complete
    
    def stream_next(self):
        """Stream le contenu du regex buffer."""
        if self._stream_phase == "entry":
            self._stream_phase = "content"
            if self.include_markers and self.start_seq:
                return self.start_seq
        
        if self._stream_phase == "content" and self._stream_index < len(self._content):
            char = self._content[self._stream_index]
            self._stream_index += 1
            return char
        
        if self._stream_phase == "content":
            self._stream_phase = "exit"
            if self.include_markers and self.end_seq:
                return self.end_seq
        
        self._stream_phase = "done"
        return None
    
    def reset(self):
        super().reset()
        self._content = ""


class SequenceBufferList(SequenceBuffer):
    def __init__(self, pairs, include_markers=False, max_chars=2048, config=None):
        # Orchestrateur: pas de marqueurs propres; neutralise l'état d'entrée/sortie hérité
        super().__init__("", "", include_markers, max_chars)
        self.pairs = list(pairs)        # [(start_seq, end_seq), ...]
        self.stack = []                 # pile de sous-buffers actifs
        self._rejected_input = ""
        self._rejected = []
        self.config = config or {}      # config est un dict optionnel: { (start,end): {"include_markers": bool, "max_chars": int, ...} }
        self.string_delimiter_pairs = [
            # Chaînes classiques
            ('"', '"'),
            ("'", "'"),
            ("`", "`"),

            # Guillemets français
            ("«", "»"),

            # Guillemets allemands / suédois
            ("„", "“"),
            ("”", "”"),

            # Triple quotes (Python)
            ("'''", "'''"),
            ('"""', '"""'),
        ]

        # État de détection de fermeture alternative: plusieurs end_seq peuvent être
        # déclarés pour le même start_seq dans self.pairs (ex: ("```tool_call", "```")
        # et ("```tool_call", "</tool_call>")) pour tolérer un modèle qui mélange ses
        # marqueurs d'ouverture/fermeture. _alt_close_buffer accumule les caractères
        # du candidat de fermeture en cours, _alt_close_candidate est le end_seq visé.
        self._alt_close_buffer = ""
        self._alt_close_candidate = None

    # ---------------- Utilitaires ----------------
    def get_active(self):
        """Retourne le buffer actif; si pile vide, retourne self (orchestrateur)."""
        return self.stack[-1] if self.stack else self

    def has_active(self):
        """Retourne True si un sous-buffer est actif (pile non vide)."""
        return bool(self.stack)

    def _get_end_alternatives(self, start_seq: str):
        """Retourne dynamiquement tous les end_seq déclarés pour ce start_seq dans
        self.pairs (paires alternatives partageant le même start_seq, ex:
        ("```tool_call", "```") et ("```tool_call", "</tool_call>"))."""
        return [end for (start, end) in self.pairs if start == start_seq]

    def _spawn_alternative_start(self, failed_start_seq: str, accumulated: str):
        """Cherche, parmi self.pairs, une AUTRE paire dont le start_seq commence par
        `accumulated` (cas où plusieurs start_seq partagent un préfixe commun, ex:
        "```json" et "```tool_call" commencent tous deux par "```"). Retourne un
        nouveau buffer (pas encore alimenté) si trouvé, sinon None."""
        for (start_seq, end_seq) in self.pairs:
            if start_seq == failed_start_seq:
                continue
            if start_seq.startswith(accumulated):
                cfg = self.config.get((start_seq, end_seq), {})
                markers = cfg.get("include_markers", self.include_markers)
                max_c = cfg.get("max_chars", self.max_chars)
                if (start_seq, end_seq) in self.string_delimiter_pairs:
                    return SequenceBufferString(start_seq, end_seq, include_markers=markers, max_chars=max_c)
                return SequenceBuffer(start_seq, end_seq, include_markers=markers, max_chars=max_c)
        return None

    def _deliver_char_to_active(self, char: str):
        """Délègue un caractère confirmé comme contenu réel au buffer actif, avec la
        gestion complete/rejected habituelle."""
        active = self.get_active()
        status = active.update(char)
        if status.get("complete"):
            finished = self.stack.pop()
            if self.has_active():
                self.get_active().main_buffer.append(finished)
            else:
                self.main_buffer.append(finished)
        if status.get("rejected"):
            self.stack.pop()
            for rejected_content in status["rejected"]:
                if self.has_active():
                    self.get_active().update(rejected_content)
                else:
                    self._rejected_input += rejected_content

    def _process_close_char(self, char: str) -> bool:
        """
        Détecte la fermeture du buffer actif en tolérant le mélange de marqueurs de
        fermeture (plusieurs end_seq peuvent être associés au même start_seq dans
        self.pairs, ex: ouvert avec "```tool_call", fermé avec "</tool_call>").

        Retourne True si le caractère a été consommé par la détection de fermeture
        (qu'il ait démarré/poursuivi/terminé une fermeture, ou ait été délégué comme
        contenu après l'échec de tous les candidats). Retourne False si ce caractère
        ne correspond au début d'AUCUNE fermeture possible: dans ce cas il n'a pas
        été consommé, l'appelant doit encore tenter de spawner un enfant avant de le
        traiter comme du contenu.
        """
        active = self.get_active()
        ends = self._get_end_alternatives(active.start_seq)
        if not ends:
            return False

        # Cas simple: une seule fermeture possible, qui est la fermeture native du buffer.
        # On délègue alors au buffer lui-même (via son update), ce qui préserve sa logique
        # propre - notamment l'échappement des SequenceBufferString (post_update) que la
        # complétion forcée ci-dessous court-circuiterait. La détection d'alternatives
        # n'est utile que lorsque le même start_seq déclare plusieurs end_seq distincts.
        if self._alt_close_candidate is None and len(ends) == 1 and ends[0] == getattr(active, "end_seq", None):
            end_seq = active.end_seq
            exit_index = getattr(active, "_exit_index", 0)
            if exit_index < len(end_seq) and char == end_seq[exit_index]:
                self._deliver_char_to_active(char)
                return True
            return False

        if self._alt_close_candidate is None:
            matches = [end for end in ends if end[0] == char]
            if not matches:
                return False
            self._alt_close_candidate = matches[0]
            self._alt_close_buffer = char
        else:
            pos = len(self._alt_close_buffer)
            expected = self._alt_close_candidate[pos] if pos < len(self._alt_close_candidate) else None
            if char == expected:
                self._alt_close_buffer += char
            else:
                candidate_str = self._alt_close_buffer + char
                other_matches = [
                    end for end in ends
                    if end != self._alt_close_candidate and end.startswith(candidate_str)
                ]
                if other_matches:
                    self._alt_close_candidate = other_matches[0]
                    self._alt_close_buffer = candidate_str
                else:
                    failed = self._alt_close_buffer
                    self._alt_close_buffer = ""
                    self._alt_close_candidate = None
                    for c2 in failed:
                        self._deliver_char_to_active(c2)
                    return self._process_close_char(char)

        if self._alt_close_buffer == self._alt_close_candidate:
            matched = self._alt_close_buffer
            self._alt_close_buffer = ""
            self._alt_close_candidate = None
            # Reproduire l'état qu'aurait construit process_char() pour une fermeture
            # "native" (exit_buffer/markers corrects même si l'alternative utilisée
            # diffère de l'end_seq canonique du buffer, donc non reconnue par lui).
            active._flush_pending()
            active.exit_buffer = list(matched)
            active._exit_started = True
            active._exit_complete = True
            active._complete = True
            finished = self.stack.pop()
            if self.has_active():
                self.get_active().main_buffer.append(finished)
            else:
                self.main_buffer.append(finished)
        return True

    # ---------------- Mise à jour ----------------
              
    def update(self, token: str):
        if isinstance(token, SequenceBuffer):
            self.main_buffer.append(token)
            return self.get_status()
        elif isinstance(token, list):
            for item in token:
                self.update(item)
            return self.get_status()
        elif isinstance(token, str):
            for char in token:
                if self.has_active():
                    active = self.get_active()

                    # 0) Si le buffer actif n'a pas encore complété son entry, lui déléguer.
                    # Plusieurs start_seq peuvent partager un préfixe commun (ex: "```json"
                    # et "```tool_call" commencent tous deux par "```") : si l'entry échoue,
                    # vérifier si les caractères accumulés correspondent plutôt au début
                    # d'une AUTRE paire de self.pairs avant de tout rejeter.
                    if not active._entry_complete:
                        failed_start_seq = active.start_seq
                        status = active.update(char)
                        if status.get("complete"):
                            finished = self.stack.pop()
                            if self.has_active():
                                self.get_active().main_buffer.append(finished)
                            else:
                                self.main_buffer.append(finished)
                        if status.get("rejected"):
                            self.stack.pop()
                            rejected_chars = "".join(status["rejected"])
                            alt_buf = self._spawn_alternative_start(failed_start_seq, rejected_chars)
                            if alt_buf is not None:
                                self.stack.append(alt_buf)
                                for c2 in rejected_chars:
                                    self._deliver_char_to_active(c2)
                            else:
                                for rejected_content in status["rejected"]:
                                    if self.has_active():
                                        self.get_active().update(rejected_content)
                                    else:
                                        self._rejected_input += rejected_content
                        continue

                    # 1) Priorité à la fermeture: plusieurs end_seq peuvent être associés au
                    # même start_seq (ex: ouvert avec "```tool_call", fermé avec "</tool_call>").
                    if self._process_close_char(char):
                        continue

                    # 2) Sinon, tenter de spawner un enfant
                    spawned = False
                    for (start_seq, end_seq) in self.pairs:
                        if char == start_seq[0]:
                            # 🔹 Récupérer la config spécifique si définie
                            cfg = self.config.get((start_seq, end_seq), {})
                            markers = cfg.get("include_markers", self.include_markers)
                            max_chars = cfg.get("max_chars", self.max_chars)

                            if (start_seq, end_seq) in self.string_delimiter_pairs:
                                buf = SequenceBufferString(start_seq, end_seq, include_markers=markers, max_chars=max_chars)
                            else:
                                buf = SequenceBuffer(start_seq, end_seq, include_markers=markers, max_chars=max_chars)

                            status_child = buf.update(char)
                            self.stack.append(buf)
                            spawned = True

                            if status_child.get("complete"):
                                finished = self.stack.pop()
                                if self.has_active():
                                    self.get_active().main_buffer.append(finished)
                                else:
                                    self.main_buffer.append(finished)
                            if status_child.get("rejected"):
                                self.stack.pop()
                                for rejected_content in status_child["rejected"]:
                                    if self.has_active():
                                        self.get_active().update(rejected_content)
                                    else:
                                        self._rejected_input += rejected_content
                            break

                    if spawned:
                        continue  # enfant créé et traité

                    # 3) Sinon, déléguer au buffer actif pour consommation normale
                    status = active.update(char)
                    if status.get("complete"):
                        finished = self.stack.pop()
                        if self.has_active():
                            self.get_active().main_buffer.append(finished)
                        else:
                            self.main_buffer.append(finished)
                    if status.get("rejected"):
                        self.stack.pop()
                        for rejected_content in status["rejected"]:
                            if self.has_active():
                                self.get_active().update(rejected_content)
                            else:
                                self._rejected_input += rejected_content
                    continue

                # 4) Pas de buffer actif → surveiller déclencheurs
                spawned = False
                for (start_seq, end_seq) in self.pairs:
                    if char == start_seq[0]:
                        cfg = self.config.get((start_seq, end_seq), {})
                        markers = cfg.get("include_markers", self.include_markers)
                        max_chars = cfg.get("max_chars", self.max_chars)

                        if (start_seq, end_seq) in self.string_delimiter_pairs:
                            buf = SequenceBufferString(start_seq, end_seq, include_markers=markers, max_chars=max_chars)
                        else:
                            buf = SequenceBuffer(start_seq, end_seq, include_markers=markers, max_chars=max_chars)

                        status = buf.update(char)
                        self.stack.append(buf)
                        spawned = True

                        # Vérifier immédiatement le statut
                        if status["complete"]:
                            finished = self.stack.pop()
                            self.main_buffer.append(finished)
                        if status["rejected"]:
                            self.stack.pop()
                            for rejected_content in status["rejected"]:
                                # Pas de buffer parent ici (on était au niveau racine)
                                self._rejected_input += rejected_content
                        break

                if not spawned:
                    #self._rejected.append(char)
                    self._rejected_input += char

            if self._rejected_input:
                self._rejected.append(self._rejected_input)
                self._rejected_input = ""

        return self.get_status()
        

    # ---------------- Delegation / état macro ----------------
    def get(self):
        active = self.get_active()
        if active is not self:
            return active.get()
        return "".join(str(item) for item in self.main_buffer)

    def get_section(self, section: str, as_str=False):
        active = self.get_active()
        if active is not self:
            return active.get_section(section, as_str)
        if section == "main":
            if as_str:
                return "".join(str(item) for item in self.main_buffer)
            return self.main_buffer
        return "" if as_str else []

    def is_active(self):
        return self.has_active()

    def is_complete(self):
        return (not self.stack) and bool(self.main_buffer)

    def get_status(self):
        if self.has_active():
            status = self.get_active().get_status()
            if self._rejected:
                status["rejected"] = status.get("rejected", []) + self._rejected
                self._rejected = []
            return status

        data = {
            "active": self.is_active(),
            "complete": self.is_complete(),
            "rejected": self._rejected,
            "content": self.get(),
            "full": self.is_full()
        }
        self._rejected = []
        return data

    def stream_next(self):
        active = self.get_active()
        if active is not self:
            return active.stream_next()
        return super().stream_next()

    def flush(self):
        active = self.get_active()
        if active is not self:
            return active.flush()
        return super().flush()

    def reset(self):
        self.stack = []
        self.main_buffer = []
        self._rejected = []
        self._alt_close_buffer = ""
        self._alt_close_candidate = None

class ReverseSequenceBufferList(SequenceBufferList):
    def __init__(self, pairs, include_markers=False, max_chars=2048):
        # inverser les paires
        reversed_pairs = [(end, start) for (start, end) in pairs]
        super().__init__(reversed_pairs, include_markers, max_chars)

    def parse_reversed(self, sequence: str):
        reversed_seq = sequence[::-1]
        for c in reversed_seq:
            self.update(c)
        return self.get_status()


class JsonParser(SequenceBufferList):
    """
    Parser JSON en streaming avec réparation post-capture.
    
    Stratégie:
    1. Le streaming capture le contenu brut le plus fidèlement possible
    2. Les caractères non reconnus sont simplement rejetés
    3. La réparation s'applique SEULEMENT sur la sortie finale (to_json, validate_and_correct)
    4. get() retourne toujours le contenu brut non modifié
    """
    def __init__(self, max_chars=2048, consolidate_whitespace=False):
        # Option pour consolider les whitespace consécutifs en un seul espace
        self.consolidate_whitespace = consolidate_whitespace
        
        # Paires qui définissent un contexte JSON (peuvent apparaître au niveau racine)
        self.json_context_pairs = [
            ("{", "}"),
            ("[", "]"),
        ]
        # Paires wrapper (peuvent encadrer du JSON). Le modèle mélange parfois les
        # marqueurs (ex: ouvre avec "```tool_call" mais ferme avec "</tool_call>") :
        # on déclare donc explicitement les paires alternatives (même start_seq,
        # end_seq différent) plutôt que d'attacher une liste de end_seq à une paire.
        self.wrapper_pairs = [
            ("<tool_call>", "</tool_call>"),
            ("<tool_call>", "```"),
            ("```json", "```"),
            ("```json", "</tool_call>"),
            ("```tool_call", "```"),
            ("```tool_call", "</tool_call>"),
        ]

        # Toutes les paires
        pairs = self.json_context_pairs + self.wrapper_pairs + [('"', '"')]

        config = {
            (start, end): {"include_markers": False}
            for start, end in self.wrapper_pairs
        }
        super().__init__(pairs, include_markers=True, max_chars=max_chars, config=config)

        # Patterns regex pour les valeurs JSON
        # IMPORTANT: Les patterns doivent être stricts sur ce qui peut DÉMARRER une valeur
        # Le pattern progressif permet de matcher partiellement pendant le streaming
        self.regex_patterns = [
            # true: doit commencer par 't', puis progressivement 'tr', 'tru', 'true'
            (r't(r(u(e)?)?)?', 'boolean'),
            # false: doit commencer par 'f', puis progressivement...
            (r'f(a(l(s(e)?)?)?)?', 'boolean'),
            # null: doit commencer par 'n'
            (r'n(u(l(l)?)?)?', 'null'),
            # nombres: DOIT commencer par un chiffre ou '-' suivi d'un chiffre
            # Le 'e'/'E' ne peut apparaître qu'APRÈS des chiffres
            (r'-?[0-9]+\.?[0-9]*([eE][+-]?[0-9]*)?', 'number'),
            (r':', 'colon'),
            (r',', 'comma'),
            (r'[ \t\n\r]+', 'whitespace'),
        ]
        
        # Patterns pour can_start: ce qui peut DÉMARRER chaque type
        # Plus strict que le pattern progressif
        self.start_patterns = {
            'boolean': re.compile(r'^[tf]$'),  # Seulement 't' ou 'f'
            'null': re.compile(r'^n$'),         # Seulement 'n'
            'number': re.compile(r'^[-0-9]$'),  # Seulement '-' ou chiffre
            'colon': re.compile(r'^:$'),
            'comma': re.compile(r'^,$'),
            'whitespace': re.compile(r'^[ \t\n\r]$'),
        }
        
        # Valeurs finales valides pour chaque type (pour valider à la fin)
        self.valid_final_patterns = {
            'boolean': re.compile(r'^(true|false)$'),
            'null': re.compile(r'^null$'),
            'number': re.compile(r'^-?[0-9]+\.?[0-9]*([eE][+-]?[0-9]+)?$'),
        }
        
        # Buffer regex actif (pour les séquences multi-caractères comme nombres, true, false, null)
        self._active_regex_buffer = None
    
    def is_inside_string(self) -> bool:
        """Retourne True si on est actuellement dans un buffer de type chaîne."""
        if not self.has_active():
            return False
        active = self.get_active()
        # Vérifier si le buffer actif est une chaîne
        return isinstance(active, SequenceBufferString)
    
    def is_in_json_context(self) -> bool:
        """Retourne True si on est dans un contexte JSON (à l'intérieur de {} ou [] ou wrapper)."""
        wrapper_starts = {start for start, _end in self.wrapper_pairs}
        for buf in self.stack:
            if hasattr(buf, 'start_seq') and hasattr(buf, 'end_seq'):
                if (buf.start_seq, buf.end_seq) in self.json_context_pairs:
                    return True
                if buf.start_seq in wrapper_starts:
                    return True
        return False

    # _get_end_alternatives, _spawn_alternative_start, _deliver_char_to_active et
    # _process_close_char sont hérités de SequenceBufferList: ils opèrent déjà sur
    # self.pairs, qui contient toutes les paires wrapper déclarées ci-dessus.

    def try_start_regex_buffer(self, char: str):
        """Tente de démarrer un buffer regex pour ce caractère. Retourne le buffer ou None."""
        for pattern, name in self.regex_patterns:
            # Utiliser start_patterns pour vérifier si ce caractère peut démarrer ce type
            start_pattern = self.start_patterns.get(name)
            if start_pattern and start_pattern.match(char):
                buf = SequenceBufferRegex(pattern, name)
                buf.update(char)
                return buf
        return None
    
    def _is_valid_regex_content(self, regex_buf) -> bool:
        """
        Vérifie si le contenu d'un buffer regex est valide.
        Pour boolean et null: doit être complet (true, false, null)
        Pour number: doit être un nombre valide
        Pour colon, comma, whitespace: toujours valide
        """
        name = regex_buf.name
        content = regex_buf.get()
        
        if not content:
            return False
        
        # Types qui n'ont pas de validation stricte (toujours valides)
        if name in ('colon', 'comma', 'whitespace'):
            return True
        
        # Types avec validation stricte
        pattern = self.valid_final_patterns.get(name)
        if pattern:
            return bool(pattern.match(content))
        
        # Type inconnu - accepter par défaut
        return True
    
    def _finalize_regex_buffer(self) -> str:
        """
        Finalise le buffer regex actif et retourne le contenu rejeté (si invalide).
        Retourne une chaîne vide si le contenu est valide et a été ajouté au parent.
        """
        if self._active_regex_buffer is None:
            return ""
        
        self._active_regex_buffer.finalize()
        content = self._active_regex_buffer.get()
        
        # Valider le contenu
        if self._is_valid_regex_content(self._active_regex_buffer):
            # Contenu valide → l'ajouter au buffer parent
            if self.has_active():
                self.get_active().main_buffer.append(self._active_regex_buffer)
            else:
                self.main_buffer.append(self._active_regex_buffer)
            self._active_regex_buffer = None
            return ""
        else:
            # Contenu invalide (ex: 't' n'est pas 'true') → rejeter
            self._active_regex_buffer = None
            return content
    
    def update(self, token: str):
        """Surcharge update pour traiter les valeurs JSON avec regex."""
        if isinstance(token, SequenceBuffer):
            self.main_buffer.append(token)
            return self.get_status()
        elif isinstance(token, list):
            for item in token:
                self.update(item)
            return self.get_status()
        elif isinstance(token, str):
            for char in token:
                # Si on a un buffer regex actif, essayer de continuer
                if self._active_regex_buffer is not None:
                    if self._active_regex_buffer.can_continue(char):
                        self._active_regex_buffer.update(char)
                        continue
                    else:
                        # Le regex buffer ne peut plus continuer - le finaliser et valider
                        rejected_content = self._finalize_regex_buffer()
                        if rejected_content:
                            self._rejected_input += rejected_content
                        # Continuer à traiter le caractère courant
                
                if self.has_active():
                    active = self.get_active()
                    
                    # Si on est dans une chaîne, tout va dans la chaîne
                    if isinstance(active, SequenceBufferString):
                        status = active.update(char)
                        if status.get("complete"):
                            finished = self.stack.pop()
                            if self.has_active():
                                self.get_active().main_buffer.append(finished)
                            else:
                                self.main_buffer.append(finished)
                        if status.get("rejected"):
                            self.stack.pop()
                            for rejected_content in status["rejected"]:
                                if self.has_active():
                                    self.get_active().update(rejected_content)
                                else:
                                    self._rejected_input += rejected_content
                        continue
                    
                    # Si le buffer actif n'a pas encore complété son entry, lui déléguer
                    if not active._entry_complete:
                        failed_start_seq = active.start_seq
                        status = active.update(char)
                        if status.get("complete"):
                            finished = self.stack.pop()
                            if self.has_active():
                                self.get_active().main_buffer.append(finished)
                            else:
                                self.main_buffer.append(finished)
                        if status.get("rejected"):
                            self.stack.pop()
                            rejected_chars = "".join(status["rejected"])
                            # Plusieurs start_seq peuvent partager un préfixe commun (ex:
                            # "```json" et "```tool_call" commencent tous deux par "```").
                            # Avant de rejeter, vérifier si ce qui a été accumulé correspond
                            # plutôt au début d'une AUTRE paire de self.pairs.
                            alt_buf = self._spawn_alternative_start(failed_start_seq, rejected_chars)
                            if alt_buf is not None:
                                self.stack.append(alt_buf)
                                for c2 in rejected_chars:
                                    self._deliver_char_to_active(c2)
                            else:
                                for rejected_content in status["rejected"]:
                                    if self.has_active():
                                        self.get_active().update(rejected_content)
                                    else:
                                        self._rejected_input += rejected_content
                        continue

                    # 1) Priorité à la fermeture: plusieurs end_seq peuvent être associés au
                    # même start_seq (ex: ouvert avec "```tool_call", fermé avec "</tool_call>").
                    # Si le caractère ne correspond au début d'aucune fermeture possible,
                    # _process_close_char ne le consomme pas (False) et on tente un spawn (2).
                    if self._process_close_char(char):
                        continue

                    # 2) Tenter de spawner un enfant (paires classiques) - respecter contexte JSON
                    spawned = False
                    in_json = self.is_in_json_context()
                    
                    for (start_seq, end_seq) in self.pairs:
                        if char == start_seq[0]:
                            # Les chaînes ne peuvent être créées qu'en contexte JSON
                            if (start_seq, end_seq) == ('"', '"') and not in_json:
                                continue
                                
                            cfg = self.config.get((start_seq, end_seq), {})
                            markers = cfg.get("include_markers", self.include_markers)
                            max_c = cfg.get("max_chars", self.max_chars)

                            if (start_seq, end_seq) in self.string_delimiter_pairs:
                                buf = SequenceBufferString(start_seq, end_seq, include_markers=markers, max_chars=max_c)
                            else:
                                buf = SequenceBuffer(start_seq, end_seq, include_markers=markers, max_chars=max_c)

                            status_child = buf.update(char)
                            self.stack.append(buf)
                            spawned = True

                            if status_child.get("complete"):
                                finished = self.stack.pop()
                                if self.has_active():
                                    self.get_active().main_buffer.append(finished)
                                else:
                                    self.main_buffer.append(finished)
                            if status_child.get("rejected"):
                                self.stack.pop()
                                for rejected_content in status_child["rejected"]:
                                    if self.has_active():
                                        self.get_active().update(rejected_content)
                                    else:
                                        self._rejected_input += rejected_content
                            break

                    if spawned:
                        continue

                    # 3) Tenter de démarrer un buffer regex - SEULEMENT en contexte JSON
                    if in_json:
                        regex_buf = self.try_start_regex_buffer(char)
                        if regex_buf:
                            if regex_buf.is_complete():
                                self.get_active().main_buffer.append(regex_buf)
                            else:
                                self._active_regex_buffer = regex_buf
                            continue

                    # 4) Caractère non reconnu - simplement rejeter
                    # Le caractère rejeté sera traité par le buffer parent ou ignoré
                    self._rejected_input += char
                    continue

                # 5) Pas de buffer actif → surveiller les déclencheurs de contexte JSON et
                # les wrappers (les chaînes ne peuvent démarrer qu'à l'intérieur d'un contexte
                # JSON déjà ouvert, donc on exclut la paire de guillemets ici)
                spawned = False
                for (start_seq, end_seq) in self.pairs:
                    if (start_seq, end_seq) == ('"', '"'):
                        continue
                    if char == start_seq[0]:
                        cfg = self.config.get((start_seq, end_seq), {})
                        markers = cfg.get("include_markers", self.include_markers)
                        max_c = cfg.get("max_chars", self.max_chars)

                        buf = SequenceBuffer(start_seq, end_seq, include_markers=markers, max_chars=max_c)

                        status = buf.update(char)
                        self.stack.append(buf)
                        spawned = True

                        if status["complete"]:
                            finished = self.stack.pop()
                            self.main_buffer.append(finished)
                        if status["rejected"]:
                            self.stack.pop()
                            for rejected_content in status["rejected"]:
                                self._rejected_input += rejected_content
                        break

                if not spawned:
                    # Au niveau racine, tout ce qui n'est pas un déclencheur JSON est rejeté
                    self._rejected_input += char

            # NE PAS finaliser le buffer regex ici - il peut continuer avec le prochain token

            if self._rejected_input:
                self._rejected.append(self._rejected_input)
                self._rejected_input = ""

        return self.get_status()
    
    def finalize(self):
        """Finalise le parsing - à appeler quand on sait que le flux est terminé."""
        if self._active_regex_buffer is not None:
            self._active_regex_buffer.finalize()
            if self.has_active():
                self.get_active().main_buffer.append(self._active_regex_buffer)
            else:
                self.main_buffer.append(self._active_regex_buffer)
            self._active_regex_buffer = None

        # Un buffer d'ouverture peut rester définitivement incomplet en fin de flux
        # (ex: un seul "`" traînant après un JSON déjà valide - on ne pouvait pas savoir
        # si la suite allait compléter "```json"/"```tool_call"). Le flux étant terminé,
        # ce n'était pas une ouverture réelle: on le rejette de façon normale (comme
        # n'importe quel caractère invalide), ce qui peut invalider le parent en cascade
        # s'il existe - on ne conserve pas du contenu qui ne s'est jamais validé.
        while self.has_active() and not self.get_active()._entry_complete:
            dangling = self.stack.pop()
            rejected_chars = dangling.get_section("entry", as_str=True)
            for char in rejected_chars:
                if self.has_active():
                    self.get_active().update(char)
                else:
                    self._rejected_input += char
        if self._rejected_input:
            self._rejected.append(self._rejected_input)
            self._rejected_input = ""

    def get(self):
        """Retourne le contenu, incluant le buffer regex actif s'il existe."""
        # Inclure le buffer regex actif dans le résultat
        active_regex_str = str(self._active_regex_buffer) if self._active_regex_buffer else ""
        
        active = self.get_active()
        if active is not self:
            result = active.get() + active_regex_str
        else:
            result = "".join(str(item) for item in self.main_buffer) + active_regex_str
        
        # Consolider les whitespace si l'option est activée
        if self.consolidate_whitespace:
            result = self._consolidate_whitespace(result)
        
        return result
    
    def _consolidate_whitespace(self, text: str) -> str:
        """Remplace les séquences de whitespace consécutifs par un seul espace (hors chaînes)."""
        result = []
        in_string = False
        escape_next = False
        i = 0
        
        while i < len(text):
            char = text[i]
            
            if escape_next:
                result.append(char)
                escape_next = False
                i += 1
                continue
            
            if char == '\\' and in_string:
                result.append(char)
                escape_next = True
                i += 1
                continue
            
            if char == '"':
                in_string = not in_string
                result.append(char)
                i += 1
                continue
            
            if in_string:
                result.append(char)
                i += 1
                continue
            
            # En dehors des chaînes, consolider les whitespace
            if char in ' \t\n\r':
                # Consommer tous les whitespace consécutifs
                while i < len(text) and text[i] in ' \t\n\r':
                    i += 1
                result.append(' ')
            else:
                result.append(char)
                i += 1
        
        return ''.join(result)

    def __str__(self):
        return super().__str__().strip()

    def __call__(self):
        return self.to_json()

    def _collect_structure(self, buffer, depth=0):
        """Collecte récursivement la structure du JSON parsé."""
        structure = []
        items = buffer.main_buffer if hasattr(buffer, 'main_buffer') else []
        
        for item in items:
            if isinstance(item, SequenceBufferString):
                structure.append({'type': 'string', 'value': str(item), 'depth': depth})
            elif isinstance(item, SequenceBufferRegex):
                structure.append({'type': item.name, 'value': str(item), 'depth': depth})
            elif isinstance(item, SequenceBuffer):
                if hasattr(item, 'start_seq'):
                    if item.start_seq == '{':
                        structure.append({'type': 'object_start', 'depth': depth})
                        structure.extend(self._collect_structure(item, depth + 1))
                        structure.append({'type': 'object_end', 'depth': depth})
                    elif item.start_seq == '[':
                        structure.append({'type': 'array_start', 'depth': depth})
                        structure.extend(self._collect_structure(item, depth + 1))
                        structure.append({'type': 'array_end', 'depth': depth})
                    else:
                        structure.extend(self._collect_structure(item, depth))
            elif isinstance(item, str):
                structure.append({'type': 'raw', 'value': item, 'depth': depth})
        
        return structure

    def validate_and_correct(self, json_str=None):
        """
        Valide et corrige le JSON parsé (ou une chaîne fournie).
        Retourne un tuple (is_valid, corrected_json, errors).
        Applique la règle de correction minimale (plus petit coût d'édition).
        
        Args:
            json_str: Chaîne JSON optionnelle. Si None, utilise le contenu du parser.
        """
        if json_str is None:
            self.finalize()
            json_str = str(self)
        
        original_str = json_str
        errors = []
        
        # D'abord, essayer de parser tel quel
        try:
            json.loads(json_str)
            return (True, json_str, [])
        except json.JSONDecodeError as e:
            errors.append(str(e))
        
        # Générer plusieurs candidats de correction
        candidates = []
        
        # Candidat 1: Corrections structurelles (virgules)
        if json_str == str(self):
            structure = self._collect_structure(self)
            corrected_structure = self._apply_structural_corrections(structure)
        else:
            # Pour une chaîne externe, on utilise juste des corrections regex
            corrected_structure = re.sub(r',\s*}', '}', json_str)
            corrected_structure = re.sub(r',\s*]', ']', corrected_structure)
            corrected_structure = re.sub(r',\s*,', ',', corrected_structure)
        candidates.append(('structural', corrected_structure))
        
        # Candidat 2: Fermer les brackets non fermés (fin)
        corrected_brackets = self._fix_unclosed_brackets(json_str)
        candidates.append(('brackets_end', corrected_brackets))
        
        # Candidat 3: Ajouter les brackets manquants (début)
        corrected_opening = self._fix_missing_opening_brackets(json_str)
        candidates.append(('brackets_start', corrected_opening))
        
        # Candidat 4: Correction des guillemets manquants
        corrected_quotes = self._fix_unclosed_strings(json_str)
        candidates.append(('quotes', corrected_quotes))
        
        # Candidat 5: Combiné (structure + brackets fin)
        corrected_combined = self._fix_unclosed_brackets(corrected_structure)
        candidates.append(('combined_sb', corrected_combined))
        
        # Candidat 6: Combiné (quotes + brackets fin)
        corrected_qb = self._fix_unclosed_brackets(corrected_quotes)
        candidates.append(('combined_qb', corrected_qb))
        
        # Candidat 7: Brackets début + fin
        corrected_both = self._fix_unclosed_brackets(
            self._fix_missing_opening_brackets(json_str)
        )
        candidates.append(('brackets_both', corrected_both))
        
        # Candidat 8: Tout combiné (structure + quotes + brackets début + fin)
        corrected_all = self._fix_unclosed_brackets(
            self._fix_missing_opening_brackets(
                self._fix_unclosed_strings(corrected_structure)
            )
        )
        candidates.append(('all', corrected_all))
        
        # Trouver le candidat valide avec le plus petit coût d'édition
        valid_candidates = []
        for name, candidate in candidates:
            try:
                json.loads(candidate)
                edit_cost = self._edit_distance(original_str, candidate)
                valid_candidates.append((edit_cost, name, candidate))
            except json.JSONDecodeError:
                pass
        
        if valid_candidates:
            # Trier par coût d'édition (plus petit d'abord)
            valid_candidates.sort(key=lambda x: x[0])
            best_cost, best_name, best_candidate = valid_candidates[0]
            return (True, best_candidate, errors)
        
        # Aucun candidat valide - essayer des corrections plus agressives
        aggressive = self._aggressive_repair(json_str)
        try:
            json.loads(aggressive)
            return (True, aggressive, errors + ["Used aggressive repair"])
        except json.JSONDecodeError as e:
            errors.append(f"All corrections failed: {e}")
            return (False, json_str, errors)
    
    def _edit_distance(self, s1: str, s2: str) -> int:
        """
        Calcule la distance d'édition (Levenshtein) entre deux chaînes.
        Représente le nombre minimal d'insertions/suppressions/substitutions.
        """
        if len(s1) < len(s2):
            return self._edit_distance(s2, s1)
        
        if len(s2) == 0:
            return len(s1)
        
        # Optimisation: utiliser seulement 2 lignes de mémoire
        previous_row = list(range(len(s2) + 1))
        
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row
        
        return previous_row[-1]
    
    def _fix_unclosed_brackets(self, json_str: str) -> str:
        """
        Ferme les brackets non fermés à la fin de la chaîne.
        Analyse le contexte pour déterminer quels brackets ajouter.
        """
        bracket_pairs = {'{': '}', '[': ']'}
        closing_brackets = {'}': '{', ']': '['}
        stack = []
        in_string = False
        escape_next = False
        
        for char in json_str:
            if escape_next:
                escape_next = False
                continue
            
            if char == '\\' and in_string:
                escape_next = True
                continue
            
            if char == '"':
                in_string = not in_string
                continue
            
            if in_string:
                continue
            
            if char in bracket_pairs:
                stack.append(char)
            elif char in closing_brackets:
                expected_open = closing_brackets[char]
                if stack and stack[-1] == expected_open:
                    stack.pop()
                # Bracket mal apparié - on l'ignore pour l'instant
        
        # Fermer tous les brackets ouverts dans l'ordre inverse
        closing = ''.join(bracket_pairs[b] for b in reversed(stack))
        return json_str + closing
    
    def _fix_missing_opening_brackets(self, json_str: str) -> str:
        """
        Ajoute les brackets d'ouverture manquants au début de la chaîne.
        Détecte les cas comme:
        - "key": "value"} → {"key": "value"}
        - 1, 2, 3] → [1, 2, 3]
        """
        json_str = json_str.strip()
        if not json_str:
            return json_str
        
        opening_brackets = {'}': '{', ']': '['}
        bracket_pairs = {'{': '}', '[': ']'}
        
        # Analyser la chaîne pour trouver les brackets non appariés
        stack = []
        in_string = False
        escape_next = False
        unmatched_closing = []  # (position, char) des fermants sans ouvrants
        
        for i, char in enumerate(json_str):
            if escape_next:
                escape_next = False
                continue
            
            if char == '\\' and in_string:
                escape_next = True
                continue
            
            if char == '"':
                in_string = not in_string
                continue
            
            if in_string:
                continue
            
            if char in bracket_pairs:
                stack.append((i, char))
            elif char in opening_brackets:
                if stack and stack[-1][1] == opening_brackets[char]:
                    stack.pop()
                else:
                    # Fermant sans ouvrant correspondant
                    unmatched_closing.append((i, char))
        
        # Si on a des fermants non appariés, ajouter les ouvrants au début
        if unmatched_closing:
            # Déterminer quels ouvrants ajouter
            opening_needed = []
            for pos, closing_char in unmatched_closing:
                opening_char = opening_brackets[closing_char]
                opening_needed.append(opening_char)
            
            # Ajouter tous les ouvrants au début
            prefix = ''.join(opening_needed)
            return prefix + json_str
        
        return json_str

    def _fix_unclosed_strings(self, json_str: str) -> str:
        """
        Ferme les chaînes non terminées.
        Détecte aussi les guillemets manquants au début d'une clé.
        """
        result = list(json_str)
        in_string = False
        escape_next = False
        string_start = -1
        insertions = []  # (position, char) à insérer
        
        i = 0
        while i < len(json_str):
            char = json_str[i]
            
            if escape_next:
                escape_next = False
                i += 1
                continue
            
            if char == '\\' and in_string:
                escape_next = True
                i += 1
                continue
            
            if char == '"':
                if in_string:
                    in_string = False
                    string_start = -1
                else:
                    in_string = True
                    string_start = i
                i += 1
                continue
            
            # Détecter une clé sans guillemet ouvrant (ex: name: "value")
            if not in_string and char == ':':
                # Chercher en arrière pour trouver le début de la clé
                j = i - 1
                while j >= 0 and json_str[j] in ' \t\n\r':
                    j -= 1
                if j >= 0 and json_str[j] != '"':
                    # Trouver le début du mot
                    key_end = j
                    while j >= 0 and json_str[j] not in ' \t\n\r{[,:':
                        j -= 1
                    key_start = j + 1
                    if key_start <= key_end:
                        # Insérer des guillemets autour de la clé
                        insertions.append((key_start, '"'))
                        insertions.append((key_end + 1, '"'))
            
            i += 1
        
        # Si on est encore dans une chaîne à la fin, la fermer
        if in_string:
            insertions.append((len(json_str), '"'))
        
        # Appliquer les insertions en ordre inverse (pour ne pas décaler les positions)
        insertions.sort(key=lambda x: x[0], reverse=True)
        for pos, char in insertions:
            result.insert(pos, char)
        
        return ''.join(result)
    
    def _aggressive_repair(self, json_str: str) -> str:
        """
        Réparation agressive: essaie plusieurs stratégies combinées.
        """
        # Stratégie 1: Nettoyer et reconstruire
        cleaned = json_str.strip()
        
        # Enlever les caractères de contrôle invalides
        cleaned = ''.join(c for c in cleaned if ord(c) >= 32 or c in '\n\r\t')
        
        # Appliquer toutes les corrections
        cleaned = self._fix_unclosed_strings(cleaned)
        cleaned = self._fix_unclosed_brackets(cleaned)
        
        # Enlever les virgules trailing de manière agressive
        cleaned = re.sub(r',\s*}', '}', cleaned)
        cleaned = re.sub(r',\s*]', ']', cleaned)
        
        # Enlever les virgules doubles
        cleaned = re.sub(r',\s*,', ',', cleaned)
        
        # Ajouter des virgules manquantes entre éléments
        # Pattern: "value" suivi de "key" sans virgule
        cleaned = re.sub(r'"\s*"', '", "', cleaned)
        
        # Pattern: } ou ] suivi de { ou [ sans virgule
        cleaned = re.sub(r'}\s*{', '}, {', cleaned)
        cleaned = re.sub(r']\s*\[', '], [', cleaned)
        cleaned = re.sub(r'}\s*\[', '}, [', cleaned)
        cleaned = re.sub(r']\s*{', '], {', cleaned)
        
        return cleaned
    
    def _apply_structural_corrections(self, structure):
        """Applique les corrections structurelles au JSON basées sur la structure parsée."""
        result = []
        prev_type = None
        prev_non_ws_type = None
        
        for i, item in enumerate(structure):
            item_type = item['type']
            
            # Trouver le prochain élément non-whitespace
            next_type = None
            for j in range(i + 1, len(structure)):
                if structure[j]['type'] != 'whitespace':
                    next_type = structure[j]['type']
                    break
            
            # Règle 1: Supprimer les virgules avant } ou ]
            if item_type == 'comma':
                if next_type in ('object_end', 'array_end', None):
                    continue
            
            # Règle 2: Supprimer les virgules en double
            if item_type == 'comma' and prev_non_ws_type == 'comma':
                continue
            
            # Règle 3: Ajouter une virgule manquante entre éléments
            if prev_non_ws_type in ('string', 'number', 'boolean', 'null', 'object_end', 'array_end'):
                if item_type in ('string', 'object_start', 'array_start', 'number', 'boolean', 'null'):
                    # Vérifier qu'on n'est pas après un colon
                    need_comma = True
                    for j in range(len(result) - 1, -1, -1):
                        stripped = result[j].strip()
                        if stripped:
                            if stripped == ':':
                                need_comma = False
                            break
                    if need_comma and result and result[-1].strip() not in (',', ''):
                        result.append(',')
            
            # Ajouter l'élément
            if item_type == 'object_start':
                result.append('{')
            elif item_type == 'object_end':
                result.append('}')
            elif item_type == 'array_start':
                result.append('[')
            elif item_type == 'array_end':
                result.append(']')
            elif item_type == 'colon':
                result.append(':')
            elif item_type == 'comma':
                result.append(',')
            elif item_type == 'whitespace':
                if self.consolidate_whitespace:
                    result.append(' ')
                else:
                    result.append(item.get('value', ' '))
            elif item_type in ('string', 'number', 'boolean', 'null', 'raw'):
                result.append(item.get('value', ''))
            
            prev_type = item_type
            if item_type != 'whitespace':
                prev_non_ws_type = item_type
        
        return ''.join(result)
    
    def repair(self):
        """
        Tente de réparer le JSON et retourne l'objet parsé.
        Retourne None si la réparation échoue.
        """
        is_valid, corrected, errors = self.validate_and_correct()
        if is_valid:
            try:
                return json.loads(corrected)
            except:
                pass
        return None

    def to_json(self):
        """
        Convertit le contenu parsé en objet Python.
        Tente d'abord le parsing direct, puis la réparation si nécessaire.
        """
        # Finaliser avant de parser
        self.finalize()
        
        json_str = str(self)
        if not json_str.strip():
            return None
        
        # Essayer de parser directement
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            pass
        
        # Tenter une réparation
        is_valid, corrected, errors = self.validate_and_correct()
        if is_valid:
            try:
                return json.loads(corrected)
            except json.JSONDecodeError:
                pass
        
        # Dernière tentative avec repair()
        repaired = self.repair()
        if repaired is not None:
            return repaired
        
        return None
    
    def reset(self):
        super().reset()
        self._active_regex_buffer = None

__version__ = "0.1.0"
