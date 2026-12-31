from hypervfx.core.wrappers import decide

DXVK = {"dxvk": ["d3d9.dll", "d3d11.dll", "dxgi.dll"]}
BOTH = {"dxvk": ["d3d9.dll"], "dgvoodoo2": ["d3d9.dll"]}


def test_dx11_with_vulkan_uses_dxvk():
    decision = decide(["d3d11.dll", "dxgi.dll"], "x64", True, DXVK, True)
    assert decision.ok and decision.kind == "dxvk"


def test_dx11_without_vulkan_refuses():
    decision = decide(["d3d11.dll"], "x64", False, DXVK, True)
    assert decision.ok is False
    assert "Vulkan" in decision.reason


def test_dx12_refuses():
    decision = decide(["d3d12.dll"], "x64", True, DXVK, False)
    assert decision.ok is False
    assert "vkd3d" in decision.reason


def test_dx9_prefers_dxvk_then_dgvoodoo():
    assert decide(["d3d9.dll"], "x86", True, BOTH, True).kind == "dxvk"
    assert decide(["d3d9.dll"], "x86", False, BOTH, True).kind == "dgvoodoo2"


def test_dx9_without_any_wrapper_refuses():
    decision = decide(["d3d9.dll"], "x86", False, {}, True)
    assert decision.ok is False


def test_unknown_arch_refuses():
    assert decide(["d3d9.dll"], "unknown", True, DXVK, True).ok is False


def test_no_graphics_imports_refuses():
    decision = decide(["kernel32.dll"], "x64", True, DXVK, False)
    assert decision.ok is False


def test_integrated_gpu_warning_on_dx11():
    decision = decide(["d3d11.dll"], "x64", True, DXVK, True)
    assert decision.ok and decision.warnings
