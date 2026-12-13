# Doğrulama planı

## Bu teslimde yapılan
- Linux + Python 3.12 / OpenSSL: 23 unittest (HTTPS, sertifika güveni, pairing, token, host/origin, rate limit, input doğrulama, logout, hata davranışı, dosya erişiminin engellenmesi, yardımcı process pipe sıralaması, bozuk frame reddi, iki listener ile CLI demo ve kapatma).
- Python syntax/compileall, Node JS syntax, Bash syntax.
- Sentetik demo gerçek ekran veya giriş yetkisi olmadan test edilir.

## GitHub'a aktarıldığında
GitHub Actions (henüz bu ortamda çalışmadı):
- Python 3.10 / 3.12 testleri.
- Chromium tablet/telefon viewport smoke test: giriş, görüntü, tıklama, trackpad, klavye, tam ekran, logout.
- macOS'ta Swift derleme ve arm64 / x86_64 cross-compile.

## Fiziksel Mac / tablet kabul testi
İlk kullanımda hassas bilgiler açık olmayan ayrı bir test çalışma alanı kullanın.

| ID | Senaryo | Beklenen |
|---|---|---|
| M01 | macOS 13+ Intel veya Apple Silicon, build | Agent derlenir, ad-hoc imza oluşur |
| M02 | İzinler kapalı | Ekran/giriş verilmez, anlaşılır terminal mesajı |
| M03 | İzinleri aç, sunucuyu yeniden başlat | Terminal capture aktif; tablete ekran gelir |
| M04 | HTTPS CA güveni olmayan istemci | Tarayıcı bağlantıyı reddeder; uyarı atlanmaz |
| M05 | iPad ana ekrana ekle, eşleştir | PWA açılır, doğru kodla bağlanır |
| M06 | Android ana ekrana ekle, eşleştir | PWA açılır, doğru kodla bağlanır |
| M07 | 4 ekran köşesine tıkla | Mac imleci doğru konumda; Retina ölçek kontrolü |
| M08 | Dokunmatik drag / çift tık / sağ tık | Finder veya test dosyasında beklenen hareket |
| M09 | İki parmak scroll / trackpad | Kaydırma yönü ve pointer kontrolü çalışır |
| M10 | Türkçe metin, emoji, fiziksel klavye | TextEdit'te yazılır; Command C/V ve Enter çalışır |
| M11 | Mac terminalinde Ctrl+C | Oturum iptal edilir, ekran ve kontrol kesilir |
| M12 | Tablet Wi-Fi kapat, Mac'te basılı tuş/drag | Yaklaşık 3–4 sn içinde release; yeniden bağlanma |
| M13 | Aynı Wi-Fi ve ayrı hücresel/VPN ağı | VPN ile bağlantı; doğrudan genel port kapalı |
| M14 | Tablet ekranını kilitle / PWA arka plan | Basılı girişler bırakılır; arka plan davranışı doğrulanır |
| M15 | Erişilebilirlik veya ekran iznini kaldır | Kontrol/capture başarılıymış gibi görünmemeli; restart gerekebilir |
| M16 | 960/1280/1600 genişlikte FPS ve CPU ölç | Bir dakika ortalama FPS, gecikme ve bant genişliği kaydet |
| M17 | Sunucu yeniden başlar | Eski cookie ve eski kod çalışmaz |
| M18 | Sleep/lock/display değişimi | Yakalama davranışı not edilir; bu sürümde destek garantisi yok |

Test sonuçları gerçek cihazda doldurulmalıdır; M01–M18 bu teslimde koşulmadı.
