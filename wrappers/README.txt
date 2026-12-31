wrappers/

dxvk/x64 and dxvk/x86 hold the DXVK DLLs (zlib licence, (c) Philip Rebohle).
The release build downloads them from the official DXVK GitHub release and packs
them into the exe; on first run the app copies them here so they live on the drive.

dgvoodoo2/ is intentionally empty: dgVoodoo2 is freeware but not redistributable,
so you install it yourself. Download it from dege.freeweb.hu/dgVoodoo2, then copy
MS/x86/D3D9.dll, D3D8.dll, DDraw.dll, D3DImm.dll and DDraw.dll (or the x64 set)
into wrappers/dgvoodoo2/x64 or wrappers/dgvoodoo2/x86.
