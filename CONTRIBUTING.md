# Katkı rehberi

1. Git dalı açın, küçük odaklı değişiklik yapın.
2. Python standart kütüphane bağımlılık politikasını koruyun veya yeni bağımlılığın nedenini belgelendirin.
3. Protokol değişikliğinde doğrulama ve yetkisiz istek testlerini ekleyin.
4. `python3 -m unittest discover -s tests -v` çalıştırın.
5. Swift değişikliğini macOS'ta derleyin; gerçek izin gerektiren testleri yalnız kendi test cihazınızda yapın.
6. Gizli anahtar, kod, cookie, cihaz adı/IP veya kişisel ekran görüntüsü içermediğinden emin olun.

Üretim güvenliği iddiası için bağımsız inceleme gerekir. Kötüye kullanımı kolaylaştıracak gizli erişim, yetki atlatma, kalıcı gizli servis ve açık internet yayınlaması bu projenin kapsamı dışındadır.
