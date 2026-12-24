"""Un lecteur de SSML fait de tampons de séquences : `parse_ssml_segments(ssml)` -> [TTSSegment] (texte, silences, vitesse,
émotion), à passer à un moteur de voix au choix.

SPDX-License-Identifier: MPL-2.0
"""
import re
from dataclasses import dataclass
from typing import List, Dict, Optional, Any

from . import SequenceBuffer, SequenceBufferList

# -------------------------------------------------------------------
# 4) Parser SSML → liste de TTSSegment
# -------------------------------------------------------------------

@dataclass
class TTSSegment:
    """Représente un segment de parole avec ses paramètres XTTS."""
    text: str = ""
    emotion: str = "neutral"
    is_silence: bool = False
    silence_ms: int = 0
    speed: float = 1.0
    temperature: float = 0.75
    cfg_strength: float = 2.0

# -------------------------------------------------------------------
# XML Parsing Logic via SequenceBuffer
# -------------------------------------------------------------------

class XMLTagParser(SequenceBufferList):
    """
    Parser XML spécialisé pour extraire le nom du tag et les attributs
    en utilisant exclusivement la logique de SequenceBufferList.

    Une valeur d'attribut est lue par un SequenceBuffer ouvert sur =" (ou =') et refermé
    sur le guillemet : le texte hors valeur (` rate`, ` interpret-as`) reste dans
    main_buffer, et la clé d'une valeur est le dernier mot du texte qui la précède.
    Des espaces autour de « = » sont permis (`rate = "slow"`). Une valeur ne s'imbrique pas :
    un « = » ou un guillemet de l'autre sorte, dans une valeur, en fait partie ; une valeur
    sans guillemets (`a=b`) n'est pas un attribut.
    """
    def __init__(self):
        # On capture les valeurs d'attributs entre =" et " ou =' et '
        super().__init__([('="', '"'), ("='", "'")], include_markers=False)
        self.tag_name = ""
        self.attributes = {}
        self.is_self_closing = False
        self.is_closing = False
        self._egal = False                  # un « = » vient d'être lu : le guillemet qui suit ouvre la valeur

    def update(self, token):
        if not isinstance(token, str):
            return super().update(token)
        for char in token:
            if self.has_active():
                status = self.get_active().update(char)
                if status["complete"]:
                    self.main_buffer.append(self.stack.pop())   # la valeur lue, refermée sur son guillemet
                continue
            if self._egal:
                if char.isspace():
                    continue                                    # `rate= "slow"` : les espaces entre = et le guillemet
                self._egal = False
                # Le guillemet choisit la paire : =" se referme sur ", =' sur '
                paire = next((p for p in self.pairs if char == p[0][1]), None)
                if paire is None:
                    self._pending_content += "=" + char         # un = sans guillemet : du texte, pas une valeur
                    continue
                valeur = SequenceBuffer(paire[0], paire[1], include_markers=False, max_chars=self.max_chars)
                valeur.update(paire[0])
                self.stack.append(valeur)
                continue
            if char == "=":
                # Flush avant d'ouvrir la valeur : la clé reste un morceau à part
                self._flush_pending()
                self._egal = True
                continue
            self._pending_content += char                       # la clé, et ce qui sépare les attributs
        return self.get_status()

    def parse_tag(self, tag_str: str):
        """Décompose une chaîne de tag (ex: <emotion type="happy"> ou </emotion>)"""
        self.attributes = {}
        self.main_buffer = []
        self.stack = []
        self._egal = False
        self._pending_content = ""
        self.is_closing = False
        self.is_self_closing = False
        
        clean = tag_str.strip("<> ")
        if clean.endswith("/"):
            self.is_self_closing = True
            clean = clean[:-1].strip()
        
        if clean.startswith("/"):
            self.is_closing = True
            self.tag_name = clean[1:].strip()
            return self.tag_name, self.attributes, True, False

        parts = clean.split(None, 1)
        self.tag_name = parts[0]
        
        if len(parts) > 1:
            self.update(parts[1])
            # Flush final pour capturer le texte après le dernier attribut
            self._flush_pending()
            
            current_key = ""
            for item in self.main_buffer:
                if isinstance(item, str):
                    # La clé est le dernier mot du texte qui précède la valeur (ex: ' rate')
                    mots = item.replace("=", " ").split()
                    current_key = mots[-1] if mots else current_key
                elif isinstance(item, SequenceBuffer):
                    if current_key:
                        self.attributes[current_key] = str(item)
                        current_key = ""
                
        return self.tag_name, self.attributes, False, self.is_self_closing

# -------------------------------------------------------------------
# Tag Handlers Logic
# -------------------------------------------------------------------

def handle_emotion(content: str, attrs: Dict[str, str]) -> TTSSegment:
    return TTSSegment(text=content.strip(), emotion=attrs.get('type', 'neutral').lower())

def handle_break(content: str, attrs: Dict[str, str]) -> TTSSegment:
    time_str = attrs.get('time', '300ms')
    ms = 300
    if time_str.endswith("ms"):
        ms = int(time_str[:-2])
    elif time_str.endswith("s"):
        ms = int(float(time_str[:-1]) * 1000)
    return TTSSegment(text="", is_silence=True, silence_ms=ms)

def handle_emphasis(content: str, attrs: Dict[str, str]) -> TTSSegment:
    return TTSSegment(text="*" + content.strip() + "*")

def handle_prosody(content: str, attrs: Dict[str, str]) -> TTSSegment:
    rate = attrs.get('rate', '1.0')
    speed = 1.0
    if rate in ("slow", "x-slow"): speed = 0.6
    elif rate in ("fast", "x-fast"): speed = 1.4
    else:
        try: speed = float(rate)
        except ValueError: pass
    return TTSSegment(text=content.strip(), speed=speed)

def handle_whispered(content: str, attrs: Dict[str, str]) -> TTSSegment:
    return TTSSegment(text="(chuchoté) " + content.strip())

def handle_say_as(content: str, attrs: Dict[str, str]) -> TTSSegment:
    if attrs.get('interpret-as') == 'characters':
        content = content.strip()
        spelled = ". ".join(list(content)) + "."
        return TTSSegment(text=spelled)
    return TTSSegment(text=content.strip())

# Registry of tag names and their handlers
SSML_TAG_HANDLERS = {
    "emotion": handle_emotion,
    "break": handle_break,
    "emphasis": handle_emphasis,
    "prosody": handle_prosody,
    "whispered": handle_whispered,
    "say-as": handle_say_as,
}

class SSMLParser(SequenceBufferList):
    """
    Parser SSML utilisant un stack pour gérer l'imbrication des tags.
    Utilise XMLTagParser pour décomposer chaque tag.
    """
    def __init__(self, max_chars=4096):
        # Un seul type de pair : tout tag XML
        super().__init__([("<", ">")], include_markers=True, max_chars=max_chars)
        
    def to_segments(self) -> List[TTSSegment]:
        segments = []
        tag_stack = [] # Pile des tags actifs: [{"name": "emotion", "attrs": {...}}, ...]
        
        # Helper pour construire l'état courant à partir du stack
        def get_current_params():
            params = {"emotion": "neutral", "speed": 1.0, "temperature": 0.75, "cfg_strength": 2.0}
            for tag in tag_stack:
                name = tag["name"]
                attrs = tag["attrs"]
                if name == "emotion":
                    params["emotion"] = attrs.get("type", params["emotion"]).lower()
                elif name == "prosody":
                    rate = attrs.get("rate", "1.0")
                    if rate in ("slow", "x-slow"): params["speed"] = 0.6
                    elif rate in ("fast", "x-fast"): params["speed"] = 1.4
                    else:
                        try: params["speed"] = float(rate)
                        except ValueError: pass
                # TODO: ajouter d'autres paramètres au besoin
            return params

        for item in self.main_buffer:
            if isinstance(item, str):
                text = item.strip()
                if text:
                    params = get_current_params()
                    segments.append(TTSSegment(text=text, **params))
            elif isinstance(item, SequenceBuffer):
                tag_parser = XMLTagParser()
                tag_name, attrs, is_closing, is_self_closing = tag_parser.parse_tag(str(item))
                
                if tag_name == "break":
                    # Spécial: break génère un segment de silence immédiat
                    time_str = attrs.get('time', '300ms')
                    ms = 300
                    if time_str.endswith("ms"): ms = int(time_str[:-2])
                    elif time_str.endswith("s"): ms = int(float(time_str[:-1]) * 1000)
                    segments.append(TTSSegment(text="", is_silence=True, silence_ms=ms))
                elif is_closing:
                    if tag_stack and tag_stack[-1]["name"] == tag_name:
                        tag_stack.pop()
                elif is_self_closing:
                    pass # Déjà géré (comme break) ou ignoré pour l'instant
                else:
                    # Ouverture de tag
                    tag_stack.append({"name": tag_name, "attrs": attrs})
        
        # Reliquat
        if self._pending_content:
            text = self._pending_content.strip()
            if text:
                segments.append(TTSSegment(text=text, **get_current_params()))
                
        return self._merge_segments(segments)

    def _merge_segments(self, segments: List[TTSSegment]) -> List[TTSSegment]:
        if not segments: return []
        merged = []
        for seg in segments:
            if (merged and not seg.is_silence and not merged[-1].is_silence and
                seg.speed == merged[-1].speed and
                seg.emotion == merged[-1].emotion and
                seg.temperature == merged[-1].temperature and
                seg.cfg_strength == merged[-1].cfg_strength):
                # Éviter de doubler les espaces
                sep = " " if not merged[-1].text.endswith(" ") and not seg.text.startswith(" ") else ""
                merged[-1].text += sep + seg.text
            else:
                merged.append(seg)
        return merged

    def update(self, token: str):
        # On utilise l'update standard mais on flush le pending content quand on voit '<'
        if not isinstance(token, str): return super().update(token)
        for char in token:
            if char == '<' and not self.has_active():
                self._flush_pending()
            super().update(char)
        return self.get_status()

    def _merge_segments(self, segments: List[TTSSegment]) -> List[TTSSegment]:
        if not segments: return []
        merged = []
        for seg in segments:
            if (merged and not seg.is_silence and not merged[-1].is_silence and
                seg.speed == merged[-1].speed and
                seg.emotion == merged[-1].emotion and
                seg.temperature == merged[-1].temperature and
                seg.cfg_strength == merged[-1].cfg_strength):
                merged[-1].text += " " + seg.text
            else:
                merged.append(seg)
        return merged

    def update(self, token: str):
        if not isinstance(token, str): return super().update(token)
        for char in token:
            if self.has_active():
                super().update(char)
                continue
            
            spawned = False
            for (start_seq, _) in self.pairs:
                if char == start_seq[0]:
                    self._flush_pending()
                    super().update(char)
                    spawned = True
                    break
            if not spawned:
                self._pending_content += char
        return self.get_status()


def parse_ssml_to_segments(ssml: str) -> List[TTSSegment]:
    segments: List[TTSSegment] = []
    text = ssml

    # --- <emotion type="...">xxx</emotion> ---
    def handle_emotion(match):
        typ = match.group(1).strip().lower()
        content = match.group(2).strip()
        segments.append(TTSSegment(text=content, emotion=typ))
        return " "

    text = re.sub(
        r"<emotion\s+type=['\"]([^'\"]+)['\"]\s*>(.*?)</emotion>",
        handle_emotion,
        text,
        flags=re.DOTALL,
    )

    # --- <break time="xxx"> ---
    def handle_break(match):
        time = match.group(1)
        if time.endswith("ms"):
            ms = int(time[:-2])
        elif time.endswith("s"):
            ms = int(float(time[:-1]) * 1000)
        else:
            ms = 300
        segments.append(TTSSegment(text="", is_silence=True, silence_ms=ms))
        return " "

    text = re.sub(r"<break\s+time=['\"](+)['\"]\s*/?>", handle_break, text)

    # --- <emphasis>xxx</emphasis> ---
    text = re.sub(r"<emphasis*>(.*?)</emphasis>", r"*\1*", text)

    # --- <prosody rate="slow|fast">xxx</prosody> ---
    def handle_prosody_rate(match):
        rate = match.group(1)
        content = match.group(2).strip()
        speed = 1.0
        if rate in ("slow", "x-slow"):
            speed = 0.6
        elif rate in ("fast", "x-fast"):
            speed = 1.4
        segments.append(TTSSegment(text=content, speed=speed))
        return " "

    text = re.sub(
        r"<prosody*rate=['\"](+)['\"]*>(.*?)</prosody>",
        handle_prosody_rate,
        text,
        flags=re.DOTALL,
    )

    # --- <whispered>xxx</whispered> ---
    def handle_whispered(match):
        content = match.group(1).strip()
        segments.append(TTSSegment(text="(chuchoté) " + content))
        return " "

    text = re.sub(r"<whispered>(.*?)</whispered>", handle_whispered, text, flags=re.DOTALL)

    # --- <say-as interpret-as="characters">TTS</say-as> ---
    def handle_characters(match):
        content = match.group(1).strip()
        spelled = ". ".join(list(content)) + "."
        segments.append(TTSSegment(text=spelled))
        return " "

    text = re.sub(
        r"<say-as*interpret-as=['\"]characters['\"]*>(.*?)</say-as>",
        handle_characters,
        text,
        flags=re.DOTALL,
    )

    # --- Nettoyage des balises restantes ---
    text = re.sub(r"</?+>", "", text)

    # --- Segment résiduel ---
    residual = text.strip()
    if residual:
        segments.append(TTSSegment(text=residual))

    # --- Fusion des segments texte consécutifs compatibles ---
    merged: List[TTSSegment] = []
    for seg in segments:
        if (
            merged
            and not seg.is_silence
            and not merged[-1].is_silence
            and seg.speed == merged[-1].speed
            and seg.temperature == merged[-1].temperature
            and seg.cfg_strength == merged[-1].cfg_strength
            and seg.emotion == merged[-1].emotion
        ):
            merged[-1].text += " " + seg.text
        else:
            merged.append(seg)

    return merged


def parse_ssml_segments(ssml: str) -> List[TTSSegment]:
    """
    Parse pur : retourne la liste de TTSSegment sans générer d'audio.
    La synthèse est faite par l'appelant (un moteur de voix au choix).
    N'altère pas la logique de parsing existante (SSMLParser).
    """
    parser = SSMLParser()
    parser.update(ssml)
    return parser.to_segments()
