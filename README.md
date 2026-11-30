# Oculo 👁️🚛
**Yapay Zeka Destekli, Düşük Gecikmeli Web Kamerası Göz ve Baş Takip Sistemi**  
*Euro Truck Simulator 2 (ETS2), American Truck Simulator (ATS) ve Simülasyon Oyunları İçin Doğrudan Donanımsız Kafa Takibi*

<p align="center">
  <img src="assests/images/oculo_icon_512.png" alt="Oculo Logo" width="130" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078d4?style=for-the-badge&logo=windows" alt="Platform Windows" />
  <img src="https://img.shields.io/badge/UI-Windows%2011%20Fluent%20(PySide6)-60cdff?style=for-the-badge&logo=qt" alt="UI Windows 11" />
  <img src="https://img.shields.io/badge/AI-MediaPipe%20FaceMesh-ff6f00?style=for-the-badge&logo=google" alt="AI MediaPipe" />
  <img src="https://img.shields.io/badge/Integration-TrackIR%20%2F%20FreeTrack%20(Do%C4%9Frudan)-2ea44f?style=for-the-badge" alt="Native Integration" />
  <img src="https://img.shields.io/badge/Opentrack-Gerektirmez-brightgreen?style=for-the-badge" alt="No Opentrack Needed" />
</p>

---

## 📌 Genel Bakış
**Oculo**, standart bir USB web kamerası (veya telefon kamerası) kullanarak yüz, baş ve iris hareketlerinizi gerçek zamanlı analiz eden açık kaynaklı bir kafa ve göz takip yazılımıdır. 

Piyasadaki pahalı kızılötesi kafa takip donanımlarına (TrackIR, Tobii Eye Tracker vb.) veya karmaşık üçüncü parti köprülere (**Opentrack gerektirmez**) ihtiyaç duymaz. Doğrudan Windows Paylaşımlı Belleği (`FT_SharedMem`) üzerinden oyunlara kendini standart bir TrackIR cihazı olarak tanıtır.

Kamera karesinin yakalandığı andan oyun içi kameranın dönmesine kadar geçen süre **ortalama 14-25 ms** aralığındadır.

---

## ✨ Öne Çıkan Özellikler

- 🎮 **Opentrack Gerektirmez (Doğrudan Bellek Entegrasyonu):**
  Ekstra hiçbir aracı program açmanıza gerek yoktur. Oculo'yu açın ve oyuna girin; ETS2 ve ATS oyunu doğrudan algılar.
- 📐 **10 Noktalı 3D Baş Pozisyonu (solvePnP):**
  Alın, burun kökü, elmacık kemikleri ve çene verileriyle derinlikli 3D yüz modeli oluşturulur. Kafanızı aşırı büktüğünüzde dahi açı taklası veya eksen kayması yaşanmaz.
- 👁️ **Göz Bebeği (İris) Takibi & Baskın Göz Algılama:**
  MediaPipe 478 noktalı yüz ağı ile göz bebekleri milimetrik takip edilir. Kafa yana döndüğünde uzakta kalan gözün perspektif daralması filtrelenir; kamerayı doğrudan gören göze odaklanılarak sapmalar önlenir.
- 🔄 **Dinamik Göz Sönümleme (Mirror Look Falloff):**
  Yola bakarken (0° - 12°) göz bebeği ve baş takibi bir arada çalışır. Aynalara doğru kafanızı çevirdiğinizde (12° - 24°+) göz sönümlenir ve kontrolü %100 kararlı baş takibi devralır.
- ⚡ **1 Euro Adaptif Titreme Önleme Filtresi:**
  Yola düz bakarken el ve kafa mikro-titremelerini yok ederek görüntüyü sabitler; hızlı ayna kontrollerinde ise sıfır gecikmeyle (lag olmadan) tepki verir.
- 🛡️ **Göz Kırpma Koruması (Blink Hold):**
  Göz kırptığınızda son geçerli bakış açısı dondurulur; kabin kamerasının aşağı veya yana sıçraması engellenir.
- 🎯 **9 Noktalı Ekran Kalibrasyonu:**
  Farklı monitör boyutları ve oturma mesafeleri için 2. derece polinom ve Ridge regresyonu ile göz hareketlerini kalibre eder.
- 🎨 **Modern Windows 11 Fluent Dark Teması:**
  Windows 11 Mica tasarım diline uygun, göz yormayan karanlık arayüz, canlı telemetri bilgi kartları ve FPS/gecikme monitörü.
- ⌨️ **Evrensel Kısayol Tuşları:**
  - `F9` / `F12`: Bakış merkezini anında sıfırla (Re-center)
  - `F10`: Takibi anında duraklat / başlat (Toggle Tracking)

---

## 🛠️ Kurulum & Çalıştırma

### Yöntem 1: Kaynak Koddan Çalıştırma (Geliştirici Modu)

#### Gereksinimler:
- Windows 10 veya Windows 11 (64-bit)
- Python 3.10, 3.11 veya 3.12
- Standart USB Webcam (30 veya 60 FPS)

#### Adımlar:
```powershell
# 1. Projeyi klonlayın veya indirin
git clone https://github.com/KULLANICI_ADINIZ/oculo.git
cd oculo

# 2. Sanal ortam (venv) oluşturun ve aktif edin
python -m venv venv
.\venv\Scripts\activate

# 3. Bağımlılıkları yükleyin
pip install -r requirements.txt

# 4. Uygulamayı başlatın
python run.py
```

### Yöntem 2: Konsol (Headless / Arka Plan) Modu
Grafik arayüz çizim yükü olmadan sadece en saf ve en düşük gecikmeyle arka planda çalıştırmak için:
```powershell
python run.py --headless
```

### Yöntem 3: Tek Tıkla EXE Olarak Derleme
Bağımsız, kurulumsuz `Oculo.exe` oluşturmak isterseniz:
```powershell
python build.py
```
*Derlenen çalıştırılabilir dosya `dist/Oculo.exe` konumunda hazır olacaktır.*

---

## 🚛 ETS2 & ATS Oyun Ayarları

Oculo doğrudan TrackIR uyumlu çalıştığı için ek programa gerek yoktur:

1. **Oculo**'yu çalıştırın ve kameranızın yüzünüzü gördüğünden emin olun.
2. **Euro Truck Simulator 2** veya **American Truck Simulator**'ı başlatın.
3. Oyun içinde **Seçenekler (Options) -> Oynanış (Gameplay)** menüsüne girin.
4. **Kabin İçi Kamera / Kafa Takibi (Head Tracking)** bölümünden:
   - **Kafa Takibini Etkinleştir (Enable Head Tracking):** Açık (İşaretli) yapın.
5. İsteğe bağlı olarak **Tuşlar ve Düğmeler** menüsünden *"Kafa Takibi Merkezle"* fonksiyonuna klavyenizden `F9` veya direksiyonunuzdan bir tuş atayabilirsiniz.

> **💡 TruckersMP Uyumluluğu:** Oculo oyun dosyalarını veya oyun belleğini (RAM) modifiye etmez; işletim sisteminde donanımsal bir joystick/TrackIR cihazı gibi görünür. Çok oyunculu modlarda güvenle kullanılabilir.

---

## 🎛️ Arayüz Ayarları Rehberi

| Ayar | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| **Füzyon Ağırlığı (Baş vs Göz)** | `%80 Baş / %20 Göz` | Kameranın ne kadar baş dönüşünden, ne kadar göz bebeğinden etkileneceğini belirler. |
| **Ölü Bölge (Yaw)** | `0.0°` | Yola düz bakarken küçük kafa oynamalarında kameranın sabit kalmasını sağlar. |
| **Hassasiyet (Yaw)** | `0.5x` | Sağa-sola dönüş çarpanı. Yükseltildiğinde hafif kafa dönüşüyle aynalar rahatça görülür. |
| **Hassasiyet (Pitch)** | `0.5x` | Yukarı-aşağı bakış çarpanı (gösterge paneli ve dikiz aynası). |
| **Eğri Gücü (Yaw)** | `1.40` | İlerleyen hızlanma eğrisi. Merkezde yumuşak kalırken aynalara doğru baktıkça ivmelenir. |
| **Min Cutoff (Filtre)** | `0.20 Hz` | Düşük hızlardaki filtre eşiği. Düşük değerler titremeyi tamamen yok eder. |
| **Beta (Filtre)** | `0.042` | Hızlı kafa hareketlerindeki ivme tepkisi. Hızlı dönüşlerde sıfır gecikme sağlar. |

---

## 💡 En İyi Performans İçin İpuçları

1. **Kamera Açısı:** Kameranızı monitörünüzün tam üst veya alt ortasına, yüzünüzü karşıdan görecek şekilde konumlandırın.
2. **Aydınlatma:** Yüzünüzün önden dengeli ışık almasını sağlayın. Arkadan gelen güçlü ışık kaynakları (örneğin gündüz açık pencere) silüet oluşturabilir.
3. **Gözlük Kullanımı:** Yansıma önleyici camlar mükemmel çalışır. Parlama olursa monitör parlaklığını bir miktar kısmak iris tespitini güçlendirir.
4. **Telefonu Kamera Olarak Kullanma:** Web kameranız yoksa *DroidCam*, *Iriun Webcam* veya *Camo* ile telefonunuzu kabloyla 60 FPS webcam olarak kullanabilirsiniz.

---

## 📂 Proje Yapısı

```
oculo/
├── gazerig/
│   ├── camera.py        # Kuyruksuz, DirectShow düşük gecikmeli kamera yakalama thread'i
│   ├── tracker.py       # 10 noktalı solvePnP, iris oranı, EAR kırpma koruması, dinamik sönümleme
│   ├── output.py        # Doğrudan TrackIR/FreeTrack Windows paylaşımlı bellek (FT_SharedMem) sürücüsü
│   ├── filters.py       # 1 Euro Adaptif Filtre, ölü bölge ve non-lineer hassasiyet eğrileri
│   ├── calibration.py   # 9 noktalı Ridge regresyonlu ekran kalibrasyonu
│   ├── ui.py            # Windows 11 Fluent Dark PySide6 kontrol paneli
│   ├── config.py        # config.json ayar yönetimi ve profilleme
│   └── main.py          # GUI ve Headless CLI başlatıcıları
├── assests/images/      # Uygulama ikonları ve SVG arayüz bileşenleri
├── run.py               # Hızlı başlatıcı (otomatik venv algılamalı)
├── build.py             # Tek tıkla bağımsız PyInstaller EXE derleyici
└── requirements.txt     # Python bağımlılıkları
```

---

## 📜 Lisans & Teşekkür
Bu proje açık kaynaklıdır ve topluluk kullanımına açıktır.  
Geliştirici: **BYAcar**  
Katkıda bulunmak için lütfen bir Pull Request açmaktan veya hata bildiriminde bulunmaktan çekinmeyin!
