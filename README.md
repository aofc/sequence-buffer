# sequence-buffer

Streaming sequence buffers for Python: feed a stream **character by character** (LLM tokens, text, JSON, SSML) and
recognise delimited, **nested** sequences as they arrive — without waiting for the whole text.

No dependencies. The code and its comments are in French; the API is small.

```
pip install sequence-buffer
```

## Buffers

| Class | Recognises |
|---|---|
| `SequenceBuffer(start, end)` | one sequence between a start and an end marker (`<<`…`>>`, `*`, `##`…`##`) |
| `SequenceBufferString(quote, quote)` | a quoted string, escapes included |
| `SequenceBufferRegex(pattern)` | a sequence matched by a regular expression |
| `SequenceBufferList(pairs)` | several kinds of sequences at once, nested (a stack of buffers) |
| `ReverseSequenceBufferList(pairs)` | the same, read backwards |
| `JsonParser()` | JSON read from a stream, repaired when incomplete |

```python
from sequence_buffer import SequenceBufferList

buffers = SequenceBufferList([("<", ">"), ('"', '"')], include_markers=True)
for token in ["Say <emph", 'asis level="strong">', "hello</emphasis>"]:
    status = buffers.update(token)      # {"active", "complete", "rejected", "content", "full"}
    print(status["rejected"])           # text outside any sequence: ['Say '], [], ['hello']
print([str(b) for b in buffers.main_buffer])
# ['<emphasis level="strong">', '</emphasis>']   (the quoted value is a buffer nested in the first one)
```

Each recognised sequence becomes a buffer in `main_buffer`; text outside any sequence is handed back in
`status["rejected"]`, so the caller can pass it on as it streams.

## SSML

`sequence_buffer.ssml` reads SSML into segments for any text-to-speech engine:

```python
from sequence_buffer.ssml import parse_ssml_segments

parse_ssml_segments('<speak>Hello <break time="500ms"/> <prosody rate="slow">world</prosody></speak>')
# [TTSSegment(text='Hello'), TTSSegment(is_silence=True, silence_ms=500), TTSSegment(text='world', speed=0.6)]
```

Supported: `<break time>`, `<prosody rate>` (`slow`, `fast`, or a number), `<emotion type>`; segments with the same
settings are merged. Each `TTSSegment` has `text`, `is_silence`, `silence_ms`, `speed`, `emotion`, `temperature`,
`cfg_strength`.

## Tests

```
pip install -e ".[test]" && pytest
```

## License

[Mozilla Public License 2.0](LICENSE): use it in any project, open or not; changes to these files stay open.
