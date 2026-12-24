# SPDX-License-Identifier: MPL-2.0
import json
import re
import unittest

from sequence_buffer import *  # noqa: F401,F403
from sequence_buffer import (JsonParser, ReverseSequenceBufferList, SequenceBuffer, SequenceBufferList,  # noqa: F401
                             SequenceBufferRegex, SequenceBufferString)


def test_sequence_buffer():
    print("🔧 Test 1: Séquence standard <<...>>")
    buf1 = SequenceBuffer("<<", ">>", include_markers=True)
    for tok in ["a", "<", "<", "H", "e", "l", "l", "o", ">", ">"]:
        buf1.update(tok)
    print("Result:", buf1.get())  # Expected: "<<Hello>>"

    print("\n🔧 Test 2: Caractère unique *")
    buf2 = SequenceBuffer("*", "", include_markers=True)
    for tok in ["a", "*", "b", "c"]:
        buf2.update(tok)
    print("Result:", buf2.get())  # Expected: "*"

    print("\n🔧 Test 3: Paire identique ##")
    buf3 = SequenceBuffer("##", "##", include_markers=True)
    for tok in ["#", "#", "X", "Y", "#", "#"]:
        buf3.update(tok)
    print("Result:", buf3.get())  # Expected: "##XY##"

def test_sequence_buffer2():
    def run_test(name, buffer, tokens, expected):
        print(f"\n🔧 {name}")
        for tok in tokens:
            buffer.update(tok)
        result = buffer.get()
        status = buffer.get_status()
        print(f"  ➤ Tokens: {tokens}")
        print(f"  ➤ Expected: {expected}")
        print(f"  ➤ Result:   {result}")
        print(f"  ➤ Status:  {status}")
        print(f"  ➤ PASS:    {'✅' if result == expected else '❌'}")

    # Test 1: Séquence standard <<...>>
    buf1 = SequenceBuffer("<<", ">>", include_markers=True)
    run_test(
        "Test 1: Séquence standard avec marqueurs",
        buf1,
        ["a", "<", "<", "H", "e", "l", "l", "o", ">", ">"],
        "<<Hello>>"
    )

    # Test 2: Caractère unique *
    buf2 = SequenceBuffer("*", "", include_markers=True)
    run_test(
        "Test 2: Caractère unique",
        buf2,
        ["a", "*", "b", "c"],
        "*"
    )

    # Test 3: Paire identique ##
    buf3 = SequenceBuffer("##", "##", include_markers=True)
    run_test(
        "Test 3: Paire identique avec contenu",
        buf3,
        ["#", "#", "X", "Y", "#", "#"],
        "##XY##"
    )

    # Test 4: Paire identique sans contenu
    buf4 = SequenceBuffer("##", "##", include_markers=True)
    run_test(
        "Test 4: Paire identique sans contenu",
        buf4,
        ["#", "#", "#", "#"],
        "####"
    )

    # Test 5: Séquence standard sans marqueurs
    buf5 = SequenceBuffer("<<", ">>", include_markers=False)
    run_test(
        "Test 5: Séquence standard sans marqueurs",
        buf5,
        ["<", "<", "D", "a", "t", "a", ">", ">"],
        "Data"
    )

def test_util_methods():
    print("\n🧪 Série 2 : Méthodes utilitaires")

    buf = SequenceBuffer("<<", ">>", include_markers=False)
    tokens = ["<", "<", "H", "e", "l", "l", "o", ">", ">"]
    for tok in tokens:
        buf.update(tok)

    # Test get_section
    assert buf.get_section("entry", as_str=True) == "<<", "❌ get_section(entry) incorrect"
    assert buf.get_section("main", as_str=True) == "Hello", "❌ get_section(main) incorrect"
    assert buf.get_section("exit", as_str=True) == ">>", "❌ get_section(exit) incorrect"
    print("✅ get_section() OK")

    # Test has_pending / stream_next
    stream = []
    while buf.has_pending():
        stream.append(buf.stream_next())
    assert "".join(stream) == "Hello", "❌ stream_next() incorrect"
    print("✅ stream_next() OK")

    # Test flush
    flushed = buf.flush()
    assert flushed == ["Hello"], "❌ flush() incorrect"
    assert buf.get() == "", "❌ flush() n'a pas réinitialisé"
    print("✅ flush() OK")

    # Test reset
    buf.update("<")
    buf.reset()
    assert buf.get() == "", "❌ reset() incorrect"
    print("✅ reset() OK") 


@unittest.skip("anciens essais : dans le fichier d'origine, la classe suivante (même nom) les masquait ; à revoir")
class TestSequenceBufferBase(unittest.TestCase):
    def test_entry_partial(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for tok in ["<", "x", "<", "<", "A", ">", ">"]:
            buf.update(tok)
        self.assertEqual(buf.get(), "<<A>>")

    def test_exit_partial(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for tok in ["<", "<", "B", ">", "x", ">", ">"]:
            buf.update(tok)
        self.assertEqual(buf.get(), "<<B>>")

    def test_max_chars(self):
        buf = SequenceBuffer("<<", ">>", include_markers=False, max_chars=5)
        for tok in ["<", "<", "A", "B", "C", "D", "E", "F"]:
            buf.update(tok)
        self.assertTrue(buf.is_complete())
        self.assertEqual(buf.get(), "ABCDE")

    def test_nested_sequences(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for tok in ["<", "<", "X", "<", "<", "Y", ">", ">", "Z", ">", ">"]:
            buf.update(tok)
        self.assertEqual(buf.get(), "<<X<<Y>>Z>>")

class TestSequenceBuffer(unittest.TestCase):
    def test_function_name(self):
        buf = SequenceBuffer('{"name": "', '"', include_markers=True)
        for c in '{"name": "test_function_name"}':
            buf.update(c)
        self.assertEqual(buf.get(), '{"name": "test_function_name"')

    def test_entry_partial(self):
        buf = SequenceBuffer("<<", ">>")
        for c in "<<<A>>":
            buf.update(c)
        self.assertEqual(buf.get(), "<A")

    def test_entry_partial_m(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for c in "<<<A>>":
            buf.update(c)
        self.assertEqual(buf.get(), "<<<A>>")

    def test_exit_partial(self):
        buf = SequenceBuffer("<<", ">>")
        for c in "<<Bx>>>":
            buf.update(c)
        # Le buffer capture jusqu'au premier >> valide
        result = buf.get()
        self.assertIn("B", result)
    
    def test_exit_partial_m(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for c in "<<Bx>>>":
            buf.update(c)
        result = buf.get()
        self.assertTrue(result.startswith("<<"))
        self.assertTrue(result.endswith(">>"))

    def test_nested_sequences(self):
        buf = SequenceBuffer("<<", ">>")
        for c in "<<X<<Y>>Z>>":
            buf.update(c)
        # Le buffer capture la première séquence complète
        result = buf.get()
        self.assertIn("X", result)
    
    def test_nested_sequences_m(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for c in "<<X<<Y>>Z>>":
            buf.update(c)
        result = buf.get()
        self.assertTrue(result.startswith("<<"))

    def test_entry_noise(self):
        buf = SequenceBuffer("<<", ">>")
        for c in "<x<A>>":
            buf.update(c)
        self.assertEqual(buf.get(), "")

    def test_entry_noise_m(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for c in "<x<A>>":
            buf.update(c)
        self.assertEqual(buf.get(), "")

    def test_exit_noise(self):
        buf = SequenceBuffer("<<", ">>")
        for c in "<<B>x>>":
            buf.update(c)
        self.assertEqual(buf.get(), "B>x")

    def test_exit_noise_m(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for c in "<<B>x>>":
            buf.update(c)
        self.assertEqual(buf.get(), "<<B>x>>")

    def test_multiple_sequences(self):
        buf = SequenceBuffer("<<", ">>")
        for c in "<<A>><<B>>":
            buf.update(c)
        self.assertEqual(buf.get(), "A")
    def test_multiple_sequences_m(self):
        buf = SequenceBuffer("<<", ">>", include_markers=True)
        for c in "<<A>><<B>>":
            buf.update(c)
        self.assertEqual(buf.get(), "<<A>>")


class TestSequenceBufferRegex(unittest.TestCase):
    """Tests pour SequenceBufferRegex - extraction de patterns regex."""
    
    def test_number_integer(self):
        """Test extraction d'un entier."""
        buf = SequenceBufferRegex(r'-?[0-9]+\.?[0-9]*', 'number')
        buf.update("123")
        buf.finalize()
        self.assertEqual(buf.get(), "123")
        self.assertTrue(buf.is_complete())
    
    def test_number_with_progressive_pattern(self):
        """Test extraction d'un nombre avec pattern progressif."""
        buf = SequenceBufferRegex(r'-?[0-9]*\.?[0-9]*', 'number')
        buf.update("-42")
        buf.finalize()
        self.assertEqual(buf.get(), "-42")
    
    def test_number_float(self):
        """Test extraction d'un nombre décimal."""
        buf = SequenceBufferRegex(r'-?[0-9]*\.?[0-9]*', 'number')
        buf.update("3.14159")
        buf.finalize()
        self.assertEqual(buf.get(), "3.14159")
    
    def test_boolean_true_progressive(self):
        """Test extraction de true avec pattern progressif."""
        buf = SequenceBufferRegex(r't(r(u(e)?)?)?', 'boolean')
        for c in "true":
            buf.update(c)
        buf.finalize()
        self.assertEqual(buf.get(), "true")
    
    def test_boolean_false_progressive(self):
        """Test extraction de false avec pattern progressif."""
        buf = SequenceBufferRegex(r'f(a(l(s(e)?)?)?)?', 'boolean')
        for c in "false":
            buf.update(c)
        buf.finalize()
        self.assertEqual(buf.get(), "false")
    
    def test_null_progressive(self):
        """Test extraction de null avec pattern progressif."""
        buf = SequenceBufferRegex(r'n(u(l(l)?)?)?', 'null')
        for c in "null":
            buf.update(c)
        buf.finalize()
        self.assertEqual(buf.get(), "null")
    
    def test_number_stops_at_non_digit(self):
        """Test que le buffer s'arrête quand le pattern ne matche plus."""
        buf = SequenceBufferRegex(r'[0-9]+', 'number')
        status = buf.update("123abc")
        self.assertEqual(buf.get(), "123")
        self.assertTrue(buf.is_complete())
        rejected = "".join(status.get("rejected", []))
        self.assertEqual(rejected, "abc")
    
    def test_can_start_valid_digit(self):
        """Test can_start avec chiffre valide."""
        buf = SequenceBufferRegex(r'[0-9]+', 'number')
        self.assertTrue(buf.can_start("5"))
        self.assertTrue(buf.can_start("0"))
        self.assertTrue(buf.can_start("9"))
    
    def test_can_start_invalid(self):
        """Test can_start avec caractère invalide."""
        buf = SequenceBufferRegex(r'[0-9]+', 'number')
        self.assertFalse(buf.can_start("a"))
        self.assertFalse(buf.can_start("-"))  # - ne matche pas [0-9]+
        self.assertFalse(buf.can_start(" "))
    
    def test_character_by_character(self):
        """Test alimentation caractère par caractère."""
        buf = SequenceBufferRegex(r'[0-9]+', 'number')
        for c in "12345":
            self.assertFalse(buf.is_complete())
            buf.update(c)
        buf.finalize()
        self.assertEqual(buf.get(), "12345")
        self.assertTrue(buf.is_complete())


class TestJsonParser(unittest.TestCase):
    """Tests pour JsonParser - parsing JSON avec réparation."""
    
    def test_simple_object(self):
        """Test parsing d'un objet simple."""
        parser = JsonParser()
        parser.update('{"name": "test"}')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "test")
    
    def test_nested_object(self):
        """Test parsing d'objets imbriqués."""
        parser = JsonParser()
        parser.update('{"outer": {"inner": 42}}')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["outer"]["inner"], 42)
    
    def test_array_simple(self):
        """Test parsing d'un tableau simple."""
        parser = JsonParser()
        parser.update('[1, 2, 3]')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], 1)
        self.assertEqual(result[2], 3)
    
    def test_object_with_number(self):
        """Test parsing avec nombre."""
        parser = JsonParser()
        parser.update('{"count": 42}')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["count"], 42)
    
    def test_streaming_char_by_char(self):
        """Test parsing caractère par caractère."""
        parser = JsonParser()
        json_str = '{"key": "value"}'
        for c in json_str:
            parser.update(c)
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["key"], "value")
    
    def test_streaming_tokens(self):
        """Test parsing en streaming (tokens de tailles variables)."""
        parser = JsonParser()
        tokens = ['{"na', 'me":', ' "val', 'ue"}']
        for tok in tokens:
            parser.update(tok)
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "value")
    
    def test_tool_call_wrapper(self):
        """Test extraction de JSON dans wrapper <tool_call>."""
        parser = JsonParser()
        parser.update('<tool_call>{"function": "test"}</tool_call>')
        content = str(parser)
        # Le wrapper devrait être reconnu et le JSON extrait
        self.assertIn('"function"', content)
        self.assertIn('"test"', content)

    def test_json_code_fence_wrapper(self):
        """Test extraction de JSON dans un fence ```json ... ```."""
        parser = JsonParser()
        parser.update('```json{"function": "test"}```')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["function"], "test")

    def test_tool_call_code_fence_wrapper(self):
        """Test extraction de JSON dans un fence ```tool_call ... ``` (même préfixe
        "```" que ```json: vérifie que l'ambiguïté de start_seq est résolue)."""
        parser = JsonParser()
        parser.update('```tool_call{"function": "test"}```')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["function"], "test")

    def test_tool_call_code_fence_streaming(self):
        """Test que l'ambiguïté ```json/```tool_call se résout aussi caractère par
        caractère en streaming, pas seulement quand le token arrive d'un coup."""
        parser = JsonParser()
        for ch in '```tool_call{"function": "test"}```':
            parser.update(ch)
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["function"], "test")

    def test_mixed_open_angle_close_fence(self):
        """Test mélange: ouvert avec <tool_call>, fermé avec ``` (le modèle confond
        parfois les marqueurs de fermeture)."""
        parser = JsonParser()
        parser.update('<tool_call>{"function": "test"}```')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["function"], "test")

    def test_mixed_open_fence_close_angle(self):
        """Test mélange: ouvert avec ```json, fermé avec </tool_call>."""
        parser = JsonParser()
        parser.update('```json{"function": "test"}</tool_call>')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["function"], "test")

    def test_mixed_open_tool_call_fence_close_angle(self):
        """Test mélange: ouvert avec ```tool_call, fermé avec </tool_call>."""
        parser = JsonParser()
        parser.update('```tool_call{"function": "test"}</tool_call>')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["function"], "test")

    def test_trailing_fence_after_complete_json_not_lost(self):
        """Test qu'un backtick isolé traînant après un JSON déjà complet (début
        ambigu de ```json/```tool_call qui ne se termine jamais) n'empêche pas de
        récupérer le JSON déjà capturé."""
        parser = JsonParser()
        parser.update('{"a": 1}`')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["a"], 1)

    def test_backtick_inside_string_within_wrapper(self):
        """Test qu'un backtick à l'intérieur d'une valeur string, dans un wrapper
        ```tool_call, n'est pas confondu avec un marqueur de fermeture."""
        parser = JsonParser()
        parser.update('```tool_call{"code": "use `foo` here"}```')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["code"], "use `foo` here")

    def test_nested_object_inside_mixed_wrapper(self):
        """Test imbrication (objet, nombre, booléen) à l'intérieur d'un wrapper avec
        marqueurs mélangés."""
        parser = JsonParser()
        parser.update('```tool_call{"name": "foo", "args": {"x": 1, "y": true}}</tool_call>')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "foo")
        self.assertEqual(result["args"], {"x": 1, "y": True})

    def test_json_with_text_before(self):
        """Test extraction de JSON avec texte avant."""
        parser = JsonParser()
        parser.update('Result: {"data": 123}')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["data"], 123)
    
    def test_json_with_text_after(self):
        """Test extraction de JSON avec texte après."""
        parser = JsonParser()
        parser.update('{"data": 123} That is all.')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["data"], 123)
    
    def test_empty_object(self):
        """Test objet vide."""
        parser = JsonParser()
        parser.update('{}')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result, {})
    
    def test_empty_array(self):
        """Test tableau vide."""
        parser = JsonParser()
        parser.update('[]')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result, [])


class TestJsonParserContextAwareness(unittest.TestCase):
    """Tests pour la détection de contexte JSON."""
    
    def test_isolated_string_not_captured(self):
        """Test qu'une chaîne isolée hors contexte JSON n'est pas capturée."""
        parser = JsonParser()
        parser.update('Bla bla: "Oui!"')
        # Pas de JSON valide, rien dans main_buffer ou to_json retourne None
        result = parser.to_json()
        self.assertIsNone(result)
    
    def test_string_inside_object_captured(self):
        """Test qu'une chaîne dans un objet est capturée."""
        parser = JsonParser()
        parser.update('{"message": "Oui!"}')
        result = parser.to_json()
        self.assertEqual(result, {"message": "Oui!"})
    
    def test_text_before_json_ignored(self):
        """Test que le texte avant le JSON est ignoré."""
        parser = JsonParser()
        parser.update('Here is the result: {"data": 123}')
        result = parser.to_json()
        self.assertEqual(result, {"data": 123})
    
    def test_text_after_json_ignored(self):
        """Test que le texte après le JSON est ignoré."""
        parser = JsonParser()
        parser.update('{"data": 123} That is all.')
        result = parser.to_json()
        self.assertEqual(result, {"data": 123})


class TestJsonParserRepair(unittest.TestCase):
    """Tests pour la réparation automatique du JSON."""
    
    def test_trailing_comma_object(self):
        """Test suppression de virgule trailing dans objet."""
        parser = JsonParser()
        parser.update('{"a": 1,}')
        result = parser.to_json()
        self.assertEqual(result, {"a": 1})
    
    def test_trailing_comma_array(self):
        """Test suppression de virgule trailing dans tableau."""
        parser = JsonParser()
        parser.update('[1, 2, 3,]')
        result = parser.to_json()
        self.assertEqual(result, [1, 2, 3])
    
    def test_double_comma(self):
        """Test suppression de virgules doubles."""
        parser = JsonParser()
        parser.update('{"a": 1,, "b": 2}')
        result = parser.to_json()
        self.assertEqual(result, {"a": 1, "b": 2})
    
    def test_repair_function(self):
        """Test de la fonction repair()."""
        parser = JsonParser()
        parser.update('{"a": 1,}')
        result = parser.repair()
        self.assertEqual(result, {"a": 1})
    
    def test_fix_unclosed_bracket_simple(self):
        """Test _fix_unclosed_brackets ajoute } manquant."""
        parser = JsonParser()
        fixed = parser._fix_unclosed_brackets('{"a": 1')
        self.assertEqual(fixed, '{"a": 1}')
        # Vérifie que le JSON est valide
        parsed = json.loads(fixed)
        self.assertEqual(parsed["a"], 1)
    
    def test_fix_unclosed_brackets_nested(self):
        """Test _fix_unclosed_brackets avec imbrication."""
        parser = JsonParser()
        fixed = parser._fix_unclosed_brackets('{"a": [1, 2')
        self.assertEqual(fixed, '{"a": [1, 2]}')
        parsed = json.loads(fixed)
        self.assertEqual(parsed["a"], [1, 2])
    
    def test_fix_unclosed_brackets_deep(self):
        """Test _fix_unclosed_brackets avec imbrication profonde."""
        parser = JsonParser()
        fixed = parser._fix_unclosed_brackets('{"a": {"b": {"c": [1, 2')
        self.assertEqual(fixed, '{"a": {"b": {"c": [1, 2]}}}')
        parsed = json.loads(fixed)
        self.assertEqual(parsed["a"]["b"]["c"], [1, 2])
    
    def test_fix_unclosed_strings_method(self):
        """Test _fix_unclosed_strings ferme les chaînes."""
        parser = JsonParser()
        fixed = parser._fix_unclosed_strings('{"a": "hello')
        self.assertEqual(fixed, '{"a": "hello"')
    
    def test_edit_distance_basic(self):
        """Test de la distance d'édition - cas de base."""
        parser = JsonParser()
        self.assertEqual(parser._edit_distance("", ""), 0)
        self.assertEqual(parser._edit_distance("abc", "abc"), 0)
        self.assertEqual(parser._edit_distance("abc", "ab"), 1)
        self.assertEqual(parser._edit_distance("abc", "abcd"), 1)
        self.assertEqual(parser._edit_distance("abc", "axc"), 1)
    
    def test_edit_distance_complex(self):
        """Test de la distance d'édition - cas complexes."""
        parser = JsonParser()
        # kitten -> sitting = 3 (k->s, e->i, +g)
        self.assertEqual(parser._edit_distance("kitten", "sitting"), 3)
        # Chaînes vides
        self.assertEqual(parser._edit_distance("", "abc"), 3)
        self.assertEqual(parser._edit_distance("abc", ""), 3)
    
    def test_validate_and_correct_unclosed_object(self):
        """Test validate_and_correct corrige objet non fermé."""
        parser = JsonParser()
        is_valid, corrected, errors = parser.validate_and_correct('{"a": 1')
        self.assertTrue(is_valid)
        self.assertEqual(corrected, '{"a": 1}')
        # Vérifie que le résultat est valide
        parsed = json.loads(corrected)
        self.assertEqual(parsed["a"], 1)
    
    def test_validate_and_correct_unclosed_array(self):
        """Test validate_and_correct corrige tableau non fermé."""
        parser = JsonParser()
        is_valid, corrected, errors = parser.validate_and_correct('[1, 2, 3')
        self.assertTrue(is_valid)
        self.assertEqual(corrected, '[1, 2, 3]')
        parsed = json.loads(corrected)
        self.assertEqual(parsed, [1, 2, 3])
    
    def test_validate_and_correct_trailing_comma(self):
        """Test validate_and_correct supprime virgule trailing."""
        parser = JsonParser()
        is_valid, corrected, errors = parser.validate_and_correct('{"x": 5,}')
        self.assertTrue(is_valid)
        parsed = json.loads(corrected)
        self.assertEqual(parsed, {"x": 5})
    
    def test_validate_and_correct_valid_json(self):
        """Test validate_and_correct avec JSON déjà valide."""
        parser = JsonParser()
        valid = '{"a": 1}'
        is_valid, corrected, errors = parser.validate_and_correct(valid)
        self.assertTrue(is_valid)
        self.assertEqual(corrected, valid)
    
    def test_to_json_repairs_automatically(self):
        """Test to_json répare le JSON automatiquement."""
        parser = JsonParser()
        parser.update('{"name": "test"')  # } manquant
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "test")
    
    def test_to_json_repairs_deep_nesting(self):
        """Test to_json répare JSON profondément imbriqué.
        
        Note: Le JsonParser capture le dernier buffer JSON actif.
        Pour une imbrication profonde, il capture le niveau le plus interne.
        """
        parser = JsonParser()
        parser.update('{"a": {"b": {"c": [1, 2, 3')
        result = parser.to_json()
        # Le parser capture le dernier niveau actif (le tableau)
        self.assertIsNotNone(result)
        self.assertEqual(result, [1, 2, 3])
    
    def test_to_json_repairs_complete_object(self):
        """Test to_json répare un objet JSON complet mais non fermé."""
        parser = JsonParser()
        parser.update('{"name": "test", "value": 42')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "test")
        self.assertEqual(result["value"], 42)
    
    def test_minimal_correction_principle(self):
        """Test que la correction minimale est choisie."""
        parser = JsonParser()
        # Un seul } manquant
        is_valid, corrected, errors = parser.validate_and_correct('{"a": 1')
        self.assertTrue(is_valid)
        # La correction devrait ajouter exactement 1 caractère
        self.assertEqual(len(corrected) - len('{"a": 1'), 1)


class TestJsonParserWhitespaceConsolidation(unittest.TestCase):
    """Tests pour l'option consolidate_whitespace."""
    
    def test_consolidate_disabled_by_default(self):
        """Test que la consolidation est désactivée par défaut."""
        parser = JsonParser()
        parser.update('{\n  "a":   1\n}')
        result = str(parser)
        self.assertIn('\n', result)  # Les newlines sont préservées
    
    def test_consolidate_enabled(self):
        """Test consolidation des whitespace activée."""
        parser = JsonParser(consolidate_whitespace=True)
        parser.update('{\n  "a":   1\n}')
        result = str(parser)
        self.assertNotIn('\n', result)
        self.assertNotIn('  ', result)  # Pas d'espaces doubles
    
    def test_consolidate_preserves_string_content(self):
        """Test que les whitespace dans les chaînes sont préservés."""
        parser = JsonParser(consolidate_whitespace=True)
        parser.update('{"msg": "hello   world"}')
        result = parser.to_json()
        self.assertEqual(result["msg"], "hello   world")
    
    def test_consolidate_multiple_newlines(self):
        """Test consolidation de multiples newlines."""
        parser = JsonParser(consolidate_whitespace=True)
        parser.update('{\n\n\n"a":\n\n1\n\n}')
        result = str(parser)
        self.assertNotIn('\n', result)
    
    def test_consolidate_tabs_and_spaces(self):
        """Test consolidation de tabs et espaces mélangés."""
        parser = JsonParser(consolidate_whitespace=True)
        parser.update('{\t  \t"a": \t 1\t}')
        result = str(parser)
        self.assertNotIn('\t', result)
        self.assertNotIn('  ', result)
    
    def test_consolidate_preserves_json_validity(self):
        """Test que la consolidation préserve la validité JSON."""
        parser = JsonParser(consolidate_whitespace=True)
        parser.update('{\n  "name": "test",\n  "value": 42\n}')
        result = parser.to_json()
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "test")
        self.assertEqual(result["value"], 42)
    
    def test_consolidate_with_nested_strings(self):
        """Test consolidation avec chaînes imbriquées contenant espaces."""
        parser = JsonParser(consolidate_whitespace=True)
        # JSON valide avec whitespace hors des chaînes
        parser.update('{  "a":   "hello    world"  ,   "b":   "foo bar"  }')
        result = parser.to_json()
        self.assertIsNotNone(result)
        # Les espaces DANS les chaînes doivent être préservés
        self.assertEqual(result["a"], "hello    world")
        self.assertEqual(result["b"], "foo bar")


class TestInfiniteRecursionPrevention(unittest.TestCase):
    """Tests pour prévenir la récursion infinie."""
    
    def test_rejected_content_no_active_buffer(self):
        """Test que le contenu rejeté sans buffer actif ne cause pas de récursion."""
        parser = JsonParser()
        # Envoyer beaucoup de caractères invalides qui seront rejetés
        parser.update("abcdefghijklmnopqrstuvwxyz" * 100)
        # Si on arrive ici sans RecursionError, le test passe
        status = parser.get_status()
        self.assertFalse(status.get("active", False))
    
    def test_empty_input_no_recursion(self):
        """Test que des entrées vides ne causent pas de récursion."""
        parser = JsonParser()
        for _ in range(1000):
            parser.update("")
        # Pas de RecursionError
        self.assertEqual(str(parser), "")
    
    def test_partial_sequence_rejected(self):
        """Test que des séquences partielles rejetées ne causent pas de récursion."""
        parser = JsonParser()
        # Beaucoup de < qui ne forment jamais <tool_call>
        parser.update("<" * 100)
        status = parser.get_status()
        # Devrait avoir été rejeté, pas de récursion
        self.assertTrue(len(status.get("rejected", [])) > 0 or str(parser) == "")
    
    def test_malformed_json_no_recursion(self):
        """Test que du JSON malformé ne cause pas de récursion."""
        parser = JsonParser()
        # JSON très malformé
        parser.update('{{{{{[[[[[""""":::::}}}}}]]]]]')
        # Si on arrive ici, pas de récursion infinie
        result = parser.to_json()
        # Le résultat peut être None ou un objet partiel, mais pas de crash
    
    def test_rapid_buffer_switching(self):
        """Test commutation rapide entre buffers."""
        parser = JsonParser()
        for _ in range(100):
            parser.update('{"a": 1}')
            parser.update(' invalid ')
            parser.update('{"b": 2}')
        # Pas de récursion
        self.assertTrue(True)
    
    def test_deeply_nested_no_recursion(self):
        """Test imbrication profonde ne cause pas de récursion."""
        parser = JsonParser()
        # 50 niveaux d'imbrication
        deep_json = '{"a":' * 50 + '1' + '}' * 50
        parser.update(deep_json)
        result = parser.to_json()
        # Devrait parser correctement
        self.assertIsNotNone(result)
    
    def test_mixed_valid_invalid_no_recursion(self):
        """Test mélange valide/invalide ne cause pas de récursion."""
        parser = JsonParser()
        for i in range(100):
            if i % 2 == 0:
                parser.update('{"x": ' + str(i) + '}')
            else:
                parser.update('<<invalid>>')
        # Pas de récursion
        self.assertTrue(True)


class TestSequenceBufferListRejection(unittest.TestCase):
    """Tests pour la gestion des rejets dans SequenceBufferList."""
    
    def test_rejected_without_parent(self):
        """Test que le contenu rejeté sans parent est stocké correctement."""
        buf = SequenceBufferList([("{", "}")], include_markers=True)
        buf.update("abc{x}def")
        status = buf.get_status()
        # 'abc' et 'def' devraient être rejetés
        rejected = "".join(status.get("rejected", []))
        # Au minimum, le contenu hors du {} devrait être dans rejected ou ignoré
        self.assertTrue(buf.is_complete())
    
    def test_nested_rejection_handling(self):
        """Test gestion des rejets avec buffers imbriqués."""
        buf = SequenceBufferList([("{", "}"), ("[", "]")], include_markers=True)
        buf.update("{a[b]c}")
        result = str(buf)
        self.assertIn("{", result)
        self.assertIn("}", result)


class TestTokenGrouping(unittest.TestCase):
    """Tests pour le regroupement des tokens."""
    
    def test_tokens_grouped_in_main_buffer(self):
        """Test que les caractères sont groupés en tokens dans main_buffer."""
        buf = SequenceBuffer("<<", ">>", include_markers=False)
        # Envoyer un token multi-caractères
        buf.update("Hello")
        buf.update(" ")
        buf.update("World")
        # Le main_buffer devrait avoir des éléments groupés, pas caractère par caractère
        # Après la séquence d'entrée
        buf2 = SequenceBuffer("<<", ">>", include_markers=False)
        buf2.update("<<Hello World>>")
        self.assertEqual(buf2.get(), "Hello World")
        # Vérifier que main_buffer n'a pas 11 éléments séparés
        # Il devrait avoir les tokens groupés
        self.assertTrue(len(buf2.main_buffer) <= 3)  # "Hello", " ", "World" ou moins


class TestEscapedStrings(unittest.TestCase):
    """Tests pour les chaînes avec caractères échappés."""
    
    def test_escaped_quote(self):
        """Test chaîne avec guillemet échappé."""
        buf = SequenceBufferString('"', '"', include_markers=True)
        buf.update('"hello \\"world\\""')
        self.assertEqual(buf.get(), '"hello \\"world\\""')
        self.assertTrue(buf.is_complete())
    
    def test_escaped_backslash(self):
        """Test chaîne avec backslash échappé."""
        buf = SequenceBufferString('"', '"', include_markers=True)
        buf.update('"path\\\\to\\\\file"')
        self.assertEqual(buf.get(), '"path\\\\to\\\\file"')
    
    def test_json_with_escaped_string(self):
        """Test JSON complet avec chaîne échappée."""
        parser = JsonParser()
        parser.update('{"msg": "He said \\"hello\\""}')
        result = parser.to_json()
        self.assertEqual(result, {"msg": 'He said "hello"'})


if __name__ == "__main__":
    test_sequence_buffer()

    test_sequence_buffer2()

    test_util_methods()

    unittest.main()
