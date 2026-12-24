# SPDX-License-Identifier: MPL-2.0
"""sequence_buffer.ssml : les attributs des balises. Une valeur est lue par un SequenceBuffer ouvert sur =" (ou =')
et refermé sur le guillemet."""
import pytest

from sequence_buffer.ssml import XMLTagParser, parse_ssml_segments


@pytest.mark.parametrize("balise, attendu", [
    ('<break time="500ms"/>', ("break", {"time": "500ms"}, False, True)),
    ("<say-as interpret-as=\"characters\" a='b'>", ("say-as", {"interpret-as": "characters", "a": "b"}, False, False)),
    ('<prosody rate = "slow">', ("prosody", {"rate": "slow"}, False, False)),          # espaces autour de =
    ("<emotion type=\"l'ami=x\">", ("emotion", {"type": "l'ami=x"}, False, False)),    # = et ' dans une valeur
    ('<x a=b c="d">', ("x", {"c": "d"}, False, False)),                                # sans guillemets : pas un attribut
    ("<x c=\"\" d='1'>", ("x", {"c": "", "d": "1"}, False, False)),
    ("</prosody>", ("prosody", {}, True, False)),
    ("<speak>", ("speak", {}, False, False)),
])
def test_les_attributs_d_une_balise(balise, attendu):
    assert XMLTagParser().parse_tag(balise) == attendu


def test_le_meme_lecteur_sert_plusieurs_balises():
    x = XMLTagParser()
    assert x.parse_tag('<break time="1s"/>')[1] == {"time": "1s"}
    assert x.parse_tag('<prosody rate="fast">')[1] == {"rate": "fast"}


def segments(texte):
    return [(s.text, s.is_silence, s.silence_ms, s.speed, s.emotion) for s in parse_ssml_segments(texte)]


def test_les_segments_suivent_les_attributs():
    assert segments('<speak>Bonjour <break time="500ms"/> Bruno</speak>') == [
        ("Bonjour", False, 0, 1.0, "neutral"), ("", True, 500, 1.0, "neutral"), ("Bruno", False, 0, 1.0, "neutral")]
    assert segments('<speak>A <break time="1.5s"/> B</speak>')[1][2] == 1500
    assert segments('<speak>Vite <prosody rate="slow">lentement</prosody> fin</speak>') == [
        ("Vite", False, 0, 1.0, "neutral"), ("lentement", False, 0, 0.6, "neutral"), ("fin", False, 0, 1.0, "neutral")]
    assert segments('<speak><prosody rate="1.2">x</prosody></speak>')[0][3] == 1.2
    assert segments('<speak><emotion type="Happy">Youpi</emotion></speak>')[0][4] == "happy"
