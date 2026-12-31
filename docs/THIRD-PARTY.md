# Third-party files

We ship as little as possible, and nothing that we are not allowed to redistribute.

| Piece | Licence | Source | Do we ship the binaries? |
|---|---|---|---|
| DXVK (d3d9/d3d10core/d3d11/dxgi DLLs) | zlib | https://github.com/doitsujin/dxvk | Yes, fetched from the official release during the build and packed into the exe. `LICENSE` travels with them. |
| dgVoodoo2 | Freeware, redistribution not granted | https://dege.freeweb.hu/dgVoodoo2/ | No. The `wrappers/dgvoodoo2` folder is empty and the user installs it themselves. |
| Magpie | MIT | https://github.com/Blinue/Magpie | No. Named in the docs as an optional external upscaler the user installs. |
| Special K | Freeware, per-game, hooks the game process | https://www.special-k.info/ | No. Not evaluated for bundling; named in the report only. |
| Visual C++ / DirectX 9 legacy / XAudio2 / XNA / OpenAL / PhysX DLLs | Microsoft and vendor redistributable terms | Installed with the games and on the user's own PC | No. They are never in the repository or the exe. `runtimes/` on the drive is filled by copying them from a PC that already has them installed, for that machine's own use. |
| Cairo (Arabic UI font) | SIL Open Font License 1.1 | https://github.com/google/fonts/tree/main/ofl/cairo | Yes, bundled in the exe. `OFL.txt` sits next to the font. |
| Noto Naskh Arabic (fallback font) | SIL Open Font License 1.1 | https://github.com/notofonts/arabic | Yes, bundled in the exe. |
| .NET Framework | Microsoft, not file-portable | https://dotnet.microsoft.com/ | No. Named in the app as the one thing that must be installed on the PC. |

If a piece cannot be redistributed, the app either leaves it to the user or fetches it
on first run from the official release page; it never republishes someone else's binary
on the public repository.
