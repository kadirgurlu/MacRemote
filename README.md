# MacRemote

**Kişisel MacBook’unuzu Android tablet veya iPad üzerinden kontrol edin.**

MacRemote v0.1.0, açık kaynaklı ve yerelde çalışan bir **ilk geliştirme sürümüdür**. macOS tarafında Swift ile yazılmış yerel ekran/giriş yardımcısı, Python ile yazılmış HTTPS sunucusu ve tablete kurulabilen Türkçe bir web uygulaması (PWA) bulunur. Kendi Mac’iniz ve kendi ağınız için tasarlanmıştır.

> **Durum:** Linux çalışma ortamında gerçek HTTPS üzerinden 23 otomatik test geçti. macOS Swift derlemesi, ekran izinleri, gerçek tablet (Safari/Chrome) ve ağlar arası gecikme henüz fiziksel cihazda doğrulanmadı. GitHub Actions, bu paketin GitHub'a aktarılmasından sonra tarayıcı smoke testini ve iki işlemci mimarisi için Swift derlemesini çalıştıracak. Bu sürüm henüz üretim güvenlik denetiminden geçmedi; yalnızca güvenilen kişisel ağda/VPN'de kullanın.

## İlk sürüm

| Özellik | Durum |
|---|---|
| Android / iPadOS | Ortak PWA, ana ekrana eklenebilir; APK/IPA değildir |
| macOS | macOS 13+ hedefi; Intel ve Apple Silicon için yerel derleme |
| Canlı ana ekran | ScreenCaptureKit → JPEG → HTTPS; 1–15 hedef FPS, varsayılan 10 |
| Fare | Dokunarak tık, sürükleme, iki parmakla kaydırma, sol/sağ tık |
| Trackpad | Göreli imleç hareketi, tap-to-click ve scroll |
| Klavye | Fiziksel klavye (fiziksel tuş konumu), Unicode metin girişi, Mac kısayolları |
| Yerel bağlantı | Belirli bir LAN IP'sine bağlı HTTPS |
| Uzaktan bağlantı | Kişisel VPN üzerinden, port yönlendirmesi olmadan |
| Güvenlik | Tek kullanımlık 144 bit rastgele kod, 256 bit oturum token'ı, TLS, erişim iptali |
| Video / dosya / ses | İlk sürümde JPEG ekran; ses, dosya transferi ve WebRTC henüz yok |

## 1. MacBook'ta hazırlık

Gereksinimler: macOS 13 (Ventura) veya üzeri, Python 3.10+ ve Xcode Command Line Tools. Python için [resmi macOS indirmeleri](https://www.python.org/downloads/macos/) kullanılabilir. OpenSSL komut satırı aracı sistemde bulunmalıdır (`openssl version`).

Arşivi açın, Terminal ile proje klasörüne geçin:

```bash
cd MacRemote
python3 --version
xcode-select --install
```

Komut satırı araçları zaten yüklüyse bu son komut uyarı verebilir. Kurulum tamamlandıktan sonra:

```bash
bash scripts/build-macos.sh
```

Bu betik mevcut işlemci mimarisi için yerel yardımcıyı `dist/MacRemoteAgent.app` içine derler ve yerel ad-hoc imzalar. Python sunucusu için ayrıca pip paketi gerekmez. **Yönetici/root olarak çalıştırmayın.**

## 2. Yerel Wi-Fi bağlantısı

MacBook ve tablet aynı güvenilen Wi-Fi ağında olmalıdır. MacBook'un yerel IP'sini Sistem Ayarları > Ağ > Wi-Fi > Ayrıntılar bölümünden öğrenin. Aşağıdaki `192.168.1.25` **bir örnektir**; kendi adresinizle değiştirin.

### A. Kendi HTTPS sertifikanızı üretin

```bash
python3 -m macremote cert --hosts 192.168.1.25 --out certs
```

Bu komut özel bir CA sertifikası (`certs/ca.cer`, PEM karşılığı `ca.crt`), sunucu sertifikası ve özel anahtarı üretir. CA özel anahtarı geçici özel klasörde oluşturulup silinir. Sunucu sertifikasının geçerliliği 180 gündür.

**Yalnızca `ca.cer` dosyasını** güvenli bir kanalla (ör. AirDrop veya fiziksel yerel aktarım) kendi tabletinize aktarın. Sunucu özel anahtarını veya eşleştirme kodunu paylaşmayın. Mac'te gösterilen sertifika SHA-256 parmak iziyle aktarılan dosyanın parmak izini güvenilir bir yöntemle karşılaştırın. Mac'te doğrulamak için:

```bash
openssl x509 -in certs/ca.crt -noout -fingerprint -sha256
```

- **iPad:** Dosyayı açarak profil kurulumuna izin verin; ardından Ayarlar > Genel > Hakkında > Sertifika Güven Ayarları üzerinden MacRemote'a ait kök sertifikaya tam güven verin. [Apple'ın resmi açıklaması](https://support.apple.com/en-us/102390).
- **Android:** Ayarlar > Güvenlik / Gizlilik > Daha fazla güvenlik ayarı > Şifreleme ve kimlik bilgileri > Sertifika yükle > CA sertifikası seçeneği cihaz modeline göre değişebilir. Yalnızca doğruladığınız MacRemote CA'sını yükleyin. Tarayıcınız kullanıcı sertifikasını kabul etmiyorsa sertifika uyarısını atlamak yerine güvenilir bir sertifika seçin.
- Sistem güven deposuna CA eklemek önemlidir: yalnızca kendi oluşturduğunuz ve doğruladığınız CA'yı kullanın; artık ihtiyaç duymadığınızda kaldırın.

### B. Sunucuyu başlatın

```bash
python3 -m macremote serve \
  --listen 192.168.1.25:8443 \
  --hosts 192.168.1.25 \
  --cert certs/server.crt --key certs/server.key
```

macOS ilk çalıştırmada izin isteyebilir:

1. Sistem Ayarları > Gizlilik ve Güvenlik > Ekran Kaydı (daha yeni sürümlerde Ekran ve Sistem Sesi Kaydı).
2. Sistem Ayarları > Gizlilik ve Güvenlik > Erişilebilirlik.
3. Sistem tarafından listelenen MacRemote Agent/Terminal uygulamasına gerekli izni verin. Ekran izni verildikten sonra terminalde Ctrl+C ile sunucuyu durdurup aynı komutu yeniden çalıştırın; gerekirse Erişilebilirlik izninden sonra da yeniden başlatın.
4. Terminalde ekran yakalamanın aktif olduğu mesajını bekleyin. İzin veya yardımcı süreç hatası durumunda uygulama görüntüyü/girişleri iletmez.

Mac'te açık kullanıcı oturumu gerekir. Ekran ve giriş izinlerini vermediğiniz sürece MacRemote bunları atlatmaya çalışmaz.

### C. Tablet

1. Safari (iPad) veya Chrome (Android) ile `https://192.168.1.25:8443` adresini açın.
2. Tarayıcı geçerli ve güvenilir bir HTTPS bağlantısı göstermelidir. Uyarı varsa devam etmeyin.
3. Önce uygulamayı ana ekrana ekleyin: iPad'de Paylaş > Ana Ekrana Ekle (varsa Web Uygulaması olarak aç); Android'de Chrome menüsü > Ana ekrana ekle / Uygulamayı yükle.
4. Ana ekrandaki simgeyi açın; MacBook terminalinde görünen 24 karakterlik tek kullanımlık kodu girin.
5. Dokunmatik modda doğrudan ekrana dokunun; trackpad modunda imleci hareket ettirin. Klavye paneli üzerinden Unicode metin gönderilebilir.

Mac'te Ctrl+C, sunucuyu ve oturumu durdurur. Tablet üzerindeki **Bağlantıyı kes** seçeneği sunucuya ulaşırsa oturumu iptal eder ve Mac'te yeni kod üretir.

## 3. İnternetten, farklı ağlardan bağlantı (önerilen: kişisel VPN)

MacRemote **public relay veya NAT traversal hizmeti içermez**. İnternetten erişmek için Tailscale veya kendi WireGuard VPN'iniz gibi özel bir ağ kullanın.

[Tailscale hızlı başlangıç](https://tailscale.com/docs/how-to/quickstart):

1. MacBook ve Android tablet/iPad'e Tailscale kurun, kendi hesabınızda aynı özel tailnet'e bağlayın. Cihaz onayını ve çok faktörlü kimlik doğrulamayı kullanmanız önerilir.
2. MacBook'un Tailscale IPv4 adresini uygulamadaki cihaz listesinden öğrenin. Örneğin `100.64.10.25` (örnek).
3. Erişim politikasını yalnızca kendi tabletinizin MacBook'a 8443/TCP üzerinden ulaşmasına izin verecek şekilde sınırlandırın. Modemde port yönlendirmesi açmayın. Tailscale Funnel gibi genel internet yayınlama özelliklerini kullanmayın.
4. Hem yerel hem VPN erişimi için yeni bir sertifika klasörü oluşturun:

```bash
python3 -m macremote cert --hosts 192.168.1.25,100.64.10.25 --out certs-dual

python3 -m macremote serve \
  --listen 192.168.1.25:8443 \
  --listen 100.64.10.25:8443 \
  --hosts 192.168.1.25,100.64.10.25 \
  --cert certs-dual/server.crt --key certs-dual/server.key
```

Kendi IP'lerinizi yazın. Yeni CA'yı tabletinize güvenli biçimde aktarın, eski CA artık gerekmiyorsa kaldırın. Wi-Fi'de doğrudan yerel adres, uzaktayken VPN adresi kullanılabilir. Aynı VPN adresini hem evde hem dışarıda kullanmak oturumun adres değişiminde yeniden eşleştirilmesini önler. Oturum çerezi sadece girilen host'a aittir; farklı adres kullanılıyorsa mevcut oturumu kapatıp yeni kodla eşleştirin.

Sadece VPN ile kullanmak isterseniz sertifikayı yalnızca VPN IP'si için üretip `--listen VPN_IP:8443` kullanın. MacRemote genel IP'ye veya tüm arayüzlere (`0.0.0.0`) bağlanmayı reddeder. Mac'iniz uyumamalı; uyku, kilit ekranı veya oturum kapanması ekran yakalamayı kesebilir. Uzaktan uyandırma/donanım erişimi bu sürümde yoktur.

## 4. Görüntü performansı

Varsayılan hedef: 1280 piksel genişlik, 10 FPS, JPEG kalite 0.68. Düşük bant genişliğinde ayrıca şu seçenekleri ekleyin:

```bash
--width 960 --fps 6 --quality 0.45
```

Daha hızlı yerel ağda `--width 1600 --fps 15 --quality 0.8` denenebilir. FPS değerleri hedef olup garantili değildir. Ekran sabitken tekrar aktarım önlenir. Gerçek gecikme/görüntü kalitesi testleri fiziksel cihazda yapılmalıdır.

## 5. Güvenli demo — gerçek Mac kullanmadan

Linux/macOS üzerinde Python ve OpenSSL ile arayüz ve API test edilebilir. Demo yalnızca loopback'e bağlanır; gerçek ekran yakalamaz veya bilgisayarı kontrol etmez.

```bash
python3 -m macremote cert --hosts localhost,127.0.0.1 --out certs-demo
python3 -m macremote serve --demo \
  --listen 127.0.0.1:8443 \
  --hosts localhost,127.0.0.1 \
  --cert certs-demo/server.crt --key certs-demo/server.key
```

Demo'yu tarayıcıda açmadan önce, demo için oluşturulan CA'yı yerel test tarayıcısında güvenilir hale getirin. Demo CA'sını gerçek cihazda kullanmayın ve test sonrasında kaldırın.

## 6. Testler

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q macremote
node --check web/app.js
node --check web/sw.js
bash -n scripts/build-macos.sh
```

İsteğe bağlı Chromium testi (yalnızca geliştirme):

```bash
python3 -m pip install playwright==1.51.0
python3 -m playwright install chromium
PYTHONPATH=. python3 tests/browser_smoke.py
```

GitHub Actions yapısı `.github/workflows/ci.yml` içindedir. Mac'te yerel Swift derlemesi ve gerçek cihaz testleri tamamlanmadan bu sürüme üretim kararlılığı iddiası verilmez. [Manuel test listesi](docs/TEST_PLAN.md).

## 7. Proje yapısı

```text
MacRemote/
├── macremote/          # Python HTTPS, oturum, doğrulama, sertifikalar
├── native/             # Swift ScreenCaptureKit / CGEvent yardımcısı
├── web/                # Türkçe PWA, istemci, manifest ve simgeler
├── scripts/            # Mac derleme betiği
├── tests/              # HTTPS / oturum / protokol / tarayıcı testleri
├── docs/               # Mimari ve cihaz test planı
└── .github/workflows/  # CI
```

## 8. GitHub'a aktarım

Bu arşiv henüz GitHub'a gönderilmemiştir. GitHub'da boş bir depo oluşturduktan sonra (örneğin `MacRemote`), kendi oluşan depo adresinizle:

```bash
git init
git add .
git commit -m "Initial MacRemote v0.1.0"
git branch -M main
git remote add origin https://github.com/KULLANICI_ADIN/MacRemote.git
git push -u origin main
```

Sertifika ve anahtarları, eşleştirme kodlarını, özel IP yapılandırmalarınızı, kişisel ekran görüntülerini veya kayıtları GitHub'a yüklemeyin. `.gitignore` varsayılan gizli dosyaları kapsar, yine de `git status` ile kontrol edin. Proje MIT lisansı taslağıyla gelir; yayımdan önce telif satırının sizin tercihinize uygun olduğunu doğrulayın.

## Güvenlik ve yol haritası

- [SECURITY.md](SECURITY.md)
- [Mimari](docs/ARCHITECTURE.md)
- [Test planı](docs/TEST_PLAN.md)
- [Yol haritası](docs/ROADMAP.md)
- [Katkıda bulunma](CONTRIBUTING.md)

**Yalnızca size ait veya kontrol için açıkça yetkilendirildiğiniz Mac'lerde kullanın.** MacRemote arka planda gizlenmez, otomatik başlamaz ve erişim izni olmadan çalışmaz.

MIT · v0.1.0
