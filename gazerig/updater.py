"""Microsoft Store update integration.

MSIX packages are updated through Windows/Microsoft Store.
This module intentionally performs no GitHub or direct-download checks.
"""

import ctypes


def is_msix_package() -> bool:
    """Returns True when the process is running from an MSIX/AppX package."""
    try:
        package_id = ctypes.create_unicode_buffer(4096)
        package_id_size = ctypes.c_uint32(len(package_id))
        get_package_family_name = ctypes.windll.kernel32.GetPackageFamilyName
        get_package_family_name.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_wchar_p,
        ]
        result = get_package_family_name(
            ctypes.c_void_p(-1),
            ctypes.byref(package_id_size),
            package_id,
        )
        return result == 0
    except Exception:
        return False
