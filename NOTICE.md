# Third-party assets

The desktop wheel includes `align.wasm`, compiled with
[Blood 0.0.23](https://github.com/anomalyco/blood/releases/tag/v0.0.23).
The [MIT notice](blood/LICENSE) covers the linked Blood runtime.
[Wasmtime](https://github.com/bytecodealliance/wasmtime-py) is installed as
a Python dependency.

CzechCore source code does not contain the following model assets. The explicit
`czechcore download` command retrieves them for local use.

## Czech grammar correction model

- Asset: `ufal/transformer-base-geccc-mate`
- Authors: Petr Pechman, Milan Straka, Jana Straková, Jakub Náplava
- Source: <https://huggingface.co/ufal/transformer-base-geccc-mate>
- License: CC BY-NC-SA 4.0
- Pinned revision: `86338eff14fd318c3e8875c911f0778563b4b3b7`
- Paper: <https://doi.org/10.1007/978-3-032-02551-7_7>

## Czech UDPipe model

- Asset: `czech-pdt-ud-2.5-191206.udpipe`
- Source repository: <https://github.com/ufal/tsd2025-gec>
- License stated by the upstream project for UDPipe models: CC BY-NC-SA 4.0
- SHA-256: `8ced138bf1c2121cf03d2494f08c663a8b27b5218fb9c322064a7d943ba02266`

## UDPipe bindings

- Package: `ufal.udpipe`
- Source: <https://pypi.org/project/ufal.udpipe/>
- License: Mozilla Public License 2.0

## Optional portable runtime

- Project: CTranslate2 4.8.1
- Source: <https://github.com/OpenNMT/CTranslate2>
- Pinned source revision: `0d8bcd362ac75ef860ef161d6f0efad0ae439ff0`
- License: MIT
- Purpose: source-only BART conversion, C++/Android inference, beam search, and
  quantization research

Converted CTranslate2 weights retain the original Czech model license; conversion
does not make the CC BY-NC-SA model commercially usable.

The default model stack is not licensed for commercial use. Commercial
distribution requires separately licensed or replacement model assets.
