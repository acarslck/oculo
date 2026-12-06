"""Microsoft Store update integration.

MSIX packages are updated through Windows/Microsoft Store.
This module intentionally performs no GitHub or direct-download checks.
"""

import ctypes
import sys

STORE_PRODUCT_URI = "ms-windows-store://pdp/?ProductId=9N5DGZSH1VLL"
APPMODEL_ERROR_NO_PACKAGE = 15700


def is_msix_package() -> bool:
    """Returns True when the process is running from an MSIX/AppX package."""
    if sys.platform != "win32":
        return False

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
    if result == 0:
        return True
    if result == APPMODEL_ERROR_NO_PACKAGE:
        return False
    raise OSError(result, "GetPackageFamilyName failed")


async def has_mandatory_store_update(store_context=None) -> bool:
    """Check whether Microsoft Store reports a mandatory package update."""
    if store_context is None:
        from winrt.windows.services.store import StoreContext

        store_context = StoreContext.get_default()

    updates = await store_context.get_app_and_optional_store_package_updates_async()
    return any(update.mandatory for update in updates)
