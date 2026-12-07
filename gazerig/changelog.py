"""Release notes / changelog registry for Oculo (BYAcar).
Shown automatically in a modal dialog whenever the application version changes.
"""

from typing import Dict, List, TypedDict


class ReleaseNote(TypedDict):
    title: str
    date: str
    highlights: List[str]


CHANGELOG: Dict[str, ReleaseNote] = {
    "2.2.3": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Add MSIX package validation and use temporary files for packaging",

            "Kullanım belgeleri güncellendi.",

        ],

    },
    "2.2.2": {

        "title": "Hata Düzeltmeleri ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Update favicon.ico to improve branding",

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

            "Uygulama bileşenleri güncellendi.",

            "Baş ve göz takip bileşenleri güncellendi.",

            "Arayüz ve kullanıcı deneyimi güncellendi.",

            "Otomatik testler güncellendi.",

        ],

    },
    "2.1.0": {

        "title": "Yeni Özellikler ve İyileştirmeler",

        "date": "2026",

        "highlights": [

            "Uygulama ayarları ve tema tercihleri güncellendi.",

            "Uygulama bileşenleri güncellendi.",

            "Otomatik testler güncellendi.",

        ],

    },
    "2.0.0": {

        "title": "Büyük Sürüm Güncellemesi",

        "date": "2026",

        "highlights": [

            "Kullanım belgeleri güncellendi.",

            "Uygulama ayarları ve tema tercihleri güncellendi.",

            "Baş ve göz takip bileşenleri güncellendi.",

            "Arayüz ve kullanıcı deneyimi güncellendi.",

            "Otomatik testler güncellendi.",

        ],

    },
    "1.5.22": {
        "title": "Direksiyon Üzerinden Kısayol Atama",
        "date": "2026",
        "highlights": [
            "Merkezi sıfırlama ve takibi durdur/başlat kısayolları artık direksiyon üzerindeki düğmelere atanabilir.",
            "Sürüm güncellemesiyle birlikte yapılan yenilikler uygulama açılışındaki sürüm notlarında gösterilir.",
        ],
    },
    "1.1.0": {
        "title": "Kısayollar, Ayna Düzeltmesi ve Arayüz Yenilemesi",
        "date": "2026",
        "highlights": [
            "Oyun içi (ETS2/ATS) Merkezi Sıfırlama ve Durdur/Başlat kısayolları artık 100 Hz global dinleyici ile kesintisiz çalışır.",
            "Sağ panele Kısayol Tuş Atamaları bölümü eklendi (listeden seçme veya tuşa basarak atama).",
            "Ayna Görünümü açıkken kamera önizlemesindeki yazıların ters çıkması ve kafa takibinin ters dönmesi düzeltildi.",
            "9 noktalı göz kalibrasyonu öncesi rehber ekranı eklendi ve kalibrasyon kararlılığı artırıldı.",
            "Tüm alt kontrol butonları siyah-beyaz vektör ikonlarla yenilendi ve BYAcar sürüm sistemi eklendi.",
        ],
    },
    "1.0.0": {
        "title": "İlk Sürüm",
        "date": "2026",
        "highlights": [
            "Opentrack gerektirmeyen doğrudan TrackIR / FreeTrack bellek (FT_SharedMem) entegrasyonu.",
            "MediaPipe FaceLandmarker ile düşük gecikmeli baş ve göz bebeği takibi.",
            "One Euro titreşim azaltma filtresi ve ETS2/ATS ayna bakışı için özelleştirilebilir eğri ayarları.",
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
