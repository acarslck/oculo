"""Release notes / changelog registry for Oculo (BYAcar).
Shown automatically in a modal dialog whenever the application version changes.
"""

from typing import Dict, List, TypedDict


class ReleaseNote(TypedDict):
    title: str
    date: str
    highlights: List[str]


CHANGELOG: Dict[str, ReleaseNote] = {
    "2.2.8": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Bakım ve kararlılık iyileştirmeleri yapıldı.",

        ],

    },
    "2.2.7": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Arayüz ve kullanım deneyimi iyileştirildi.",

        ],

    },
    "2.2.6": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Arayüz ve kullanım deneyimi iyileştirildi.",

        ],

    },
    "2.2.5": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Bakım ve kararlılık iyileştirmeleri yapıldı.",

        ],

    },
    "2.2.4": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Bakım ve kararlılık iyileştirmeleri yapıldı.",

        ],

    },
    "2.2.3": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Uygulama güncellemeleri daha sorunsuz hale getirildi.",

            "Genel kullanım deneyimi iyileştirildi.",

        ],

    },
    "2.2.2": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Uygulamanın simgesi yenilendi.",

        ],

    },
    "2.2.1": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Bakım ve kararlılık iyileştirmeleri yapıldı.",

        ],

    },
    "2.2.0": {

        "title": "Yeni Özellikler ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Kullanım belgeleri güncellendi.",

            "Uygulama ayarları ve tema tercihleri güncellendi.",

            "Genel kullanım deneyimi iyileştirildi.",

            "Baş ve göz takibi iyileştirildi.",

            "Arayüz ve kullanım deneyimi iyileştirildi.",

        ],

    },
    "2.1.0": {

        "title": "Yeni Özellikler ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Uygulama ayarları ve tema tercihleri güncellendi.",

            "Genel kullanım deneyimi iyileştirildi.",

        ],

    },
    "2.0.0": {

        "title": "Büyük Sürüm Güncellemesi",

        "date": "2026",

        "highlights": [

            "Kullanım belgeleri güncellendi.",

            "Uygulama ayarları ve tema tercihleri güncellendi.",

            "Baş ve göz takibi iyileştirildi.",

            "Arayüz ve kullanım deneyimi iyileştirildi.",

        ],

    },
    "1.5.22": {
        "title": "Direksiyon Üzerinden Kısayol Atama",
        "date": "2026",
        "highlights": [
            "Direksiyon düğmelerine takip sıfırlama ve duraklatma kısayolları atanabilir.",
            "Yeni sürümdeki yenilikler uygulama açılışında gösterilir.",
        ],
    },
    "1.1.0": {
        "title": "Kısayollar, Ayna Düzeltmesi ve Arayüz Yenilemesi",
        "date": "2026",
        "highlights": [
            "Oyun sırasında takip sıfırlama ve duraklatma kısayolları daha güvenilir hale getirildi.",
            "Ayna görünümündeki görüntü ve takip yönüyle ilgili sorunlar giderildi.",
            "Kalibrasyon süreci kolaylaştırıldı ve daha kararlı hale getirildi.",
            "Arayüzdeki denetimler yenilendi.",
        ],
    },
    "1.0.0": {
        "title": "İlk Sürüm",
        "date": "2026",
        "highlights": [
            "Baş ve göz takibiyle oyunlardaki kamera hareketi kontrol edilebilir.",
            "Takip ayarları kişiselleştirilebilir.",
            "Daha akıcı ve doğal bir kullanım deneyimi sunuldu.",
        ],
    },
}


def get_release_note(version: str) -> ReleaseNote:
    """Returns release notes for the given version, or a fallback for unlisted patch builds."""
    if version in CHANGELOG:
        return CHANGELOG[version]
    # Fallback: match major.minor if patch isn't explicitly listed
    parts = version.split(".")
    if len(parts) >= 2:
        prefix = f"{parts[0]}.{parts[1]}."
        for ver_key, note in CHANGELOG.items():
            if ver_key.startswith(prefix):
                return note
    return {
        "title": f"Oculo v{version} Güncellemesi",
        "date": "2026",
        "highlights": [
            "Performans, kararlılık ve takip hassasiyeti iyileştirmeleri yapıldı.",
        ],
    }
