# Matrix Artifact Guard

[English](README.md) · 0.1.0 (alfa)

GitHub Actions iş akışı başlamadan önce **olası artifact adı çakışmalarını**
bulan çevrimdışı araç. Farklı matris birleşimleri veya ayrı yükleme adımları
aynı adı üretebilir. Resmî upload action'ın modern sürümlerinde her iş akışı
çalıştırmasındaki artifact adlarının birbirinden farklı olması beklenir.

Kaynaklar: [actions/upload-artifact README](https://github.com/actions/upload-artifact#not-uploading-to-the-same-artifact),
[archive kapalıyken adlandırma sorunu](https://github.com/actions/upload-artifact/issues/785)
ve [GitHub matris rehberi](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations).
Archive kapalı olduğunda adlandırma davranışı farklıdır; araç bu durumu
belirsiz bırakır. GitHub veya upstream geliştiricileriyle bağlantı iddia
edilmez.

## Hızlı başlangıç

Python 3.11 veya daha yeni bir sürüm ve PyYAML 6.0.3 gerekir. Açılan kaynak
klasöründe, tercihen sanal ortam kullanarak:

~~~sh
python -m pip install -r requirements.txt
python -m matrix_artifact_guard .github/workflows --lang tr
~~~

`python -m pip install .` ile `matrix-artifact-guard` komutu
isteğe bağlı olarak yerel kurulabilir. Bağımlılık kurulumu internet
gerektirebilir, analiz gerektirmez. PyYAML önceden yüklüyse kaynak
klasöründeki modül çevrimdışı çalışır.

~~~sh
python -m matrix_artifact_guard examples/collision.yml --lang tr
python -m matrix_artifact_guard examples/unique.yml --lang tr
python -m matrix_artifact_guard examples/incomplete.yml --json
~~~

İlk yapay örnek iki olası çakışma bulur (her OS için debug ve release aynı
adı alır). İkincisinde dört eşsiz ad vardır. Üçüncüsü iki belirsiz yol
bildirir. Örnekler çalıştırılabilir bir build değil, adlandırma analizidir.
Bir dosya veya dizin seçin. Dizin içindeki doğrudan `.yml` ve
`.yaml` dosyaları incelenir. Varsayılan `.github/workflows`.
Farklı dosyalar ayrı çalıştırmalardır; adlar birbiriyle karşılaştırılmaz.

| Çıkış kodu | Anlamı |
| --- | --- |
| 0 | Desteklenen somut adlarda tekrar ve raporlanmış belirsizlik yok |
| 1 | Olası ad tekrarı (belirsiz adaylar da bulunabilir) |
| 2 | Geçersiz veya okunamayan girdi (diğer dosyalar incelenebilir) |
| 3 | Eksik analiz; bilinen tekrar yok ancak belirsiz aday var |

`--allow-unknown` yalnızca çıkış kodu 3'ü 0 yapar; belirsizlikler
raporda kalır. Çakışma ve girdi hatalarını bastırmaz. Türkçe ve İngilizce
metin çıktısı vardır; yardım ve ham YAML hata metinleri İngilizcedir.

`--json` şema sürümü 1 olan çıktı verir: dosya adı olarak `file`,
`status`, `incomplete`, `named_uploads`,
`examined_uploads`, `collisions` (adla gruplu tekrarlar),
`unknowns` (belirsiz konum/neden) ve `errors`. Konumlar iş kimliği,
birden başlayan kaynak adım sırası ve statik matris örneği sırasıdır. Rapor
ad, konum, matris değerleri ve overwrite bilgisini içerir. Tam kaynak
metni, çözülmüş mutlak yol, artifact içeriği veya çalışma zamanındaki
sır değerleri yazılmaz. Gerçek proje değerleri yine özel olabilir;
paylaşmadan önce raporu denetleyin.

## Desteklenen kapsam

- Doğrudan `actions/upload-artifact@v4`, `@v5`, `@v6`,
  `@v7` ve bu ana sürümlerin sayısal alt/yama etiketleri. Başka
  sürümler, SHA ve dal başvuruları belirsizdir.
- Matris olmayan işler bir örnek sayılır. Sabit eksenlerin Kartezyen
  birleşimleri genişletilir; önce kısmi exclude, ardından sıralı include
  uygulanır. Include uygun özgün satırları zenginleştirebilir veya bağımsız
  satır ekleyebilir. Ayrı adımlar ve aynı değere sahip ayrı satırlar ayrı
  adaylardır.
- Matris değerleri metin (sürümler için `"3.10"` gibi tırnaklı),
  küçük tam sayı (mutlak değer ≤ 999.999.999) veya boolean. Anahtarlar
  büyük/küçük harfe duyarsızdır; yalnızca harf büyüklüğüyle farklılaşan
  anahtarlar belirsizdir. Açık include/exclude değerleri tür ve tam değerle
  eşleşir; karışık tür veya eksende yalnızca harf büyüklüğü farkı belirsizdir.
- Açık, boş olmayan sabit adlar ve
  `bundle-${{ matrix.os }}-${{ matrix.target }}` gibi
  basit ifadeler. Çevre boşlukları temizlendikten sonra adlar tam ve
  büyük/küçük harfe duyarlı karşılaştırılır. Basit path ifadeleri kabul
  edilir; yollar açılmaz veya glob çözülmez.
- Yalnızca sabit true/false koşulları. Diğer açık iş/adım koşulları
  belirsizdir. `overwrite: true` yinelenen adı güvenli hale getirmez;
  normal hata yerine değiştirme veya yarış oluşabilir.
- Belirtilmemiş veya sabit true archive. `archive: false`, dinamik archive,
  eksik/varsayılan ad, belirsiz path, dinamik ifadeler ve desteklenmeyen
  girdiler belirsizdir. Yerel composite action ve yeniden kullanılabilir
  iş akışları belirsiz gösterilir; uzak action içeriği kapsam dışıdır.
- Sınırlı PyYAML SafeLoader, `on` anahtarını korur. Açık etiketler,
  alias, merge anahtarları, yinelenen YAML anahtarları, belirsiz tam sayı
  gösterimleri reddedilir. Ondalık sayı, nesne ve null matris değerleri
  belirsizdir. Tam YAML 1.2 uygulaması veya Actions sözdizimi doğrulayıcı
  değildir.

## Sınırlar ve gizlilik

UTF-8 girdi, dosya başına 1 MiB, en çok 64 dosya, 20.000 YAML düğümü,
48 derinlik, 256 matris satırı, 16 eksen ve sınırlı değer/satır uzunluğu.
İş akışı başına 4.096 aday örnek veya 512 KiB tahmini kayıtlı rapor bütçesi\naşıldığında analiz belirsizlikle durur.
Sembolik bağlantı girişleri ve dosyaları reddedilir. Bunlar aracın
sınırlarıdır, GitHub doğrulama kuralları değildir.

Bulgu **olası yinelenen ad** demektir; gerçek yüklemenin başarısızlığını
kanıtlamaz. Adımlar atlanabilir, glob boş olabilir, iş akışı geçersiz
olabilir, platform ve sürüm davranışı değişebilir, işler iptal olabilir
veya overwrite veriyi değiştirebilir. Temiz rapor da garanti değildir.
Diğer uzak action ve script içindeki dolaylı yüklemeler, dinamik matris
ve koşullar, sırlar, sabit matris ifadesi dışındaki bağlamlar, dosya ve
artifact içeriği, izinler, sıra, yalnızca harf büyüklüğü farklı adlar ve
farklı çalıştırmalardaki artifact kimlikleri simüle edilmez.
İş akışı veya action çalıştırılmaz; ağ isteği ve dosya değişikliği yapılmaz.

Çakışma varsa işe özel bir önek ve gereken tüm matris boyutlarını eklemeyi
düşünün. Tek başına OS eklemek, aynı OS üzerinde birkaç varyant olduğunda
yeterli olmaz.

## Test ve katkı

~~~sh
python -m unittest discover -s tests -v
~~~

Testler özgün yapay akışlar ve geçici dosyalar kullanır. Önerilen GitHub
Actions yapılandırması doğrulanmış action commit kimlikleri, salt okunur
contents izni ve Python 3.11/3.12 kullanır. Kaynak arşivi, GitHub'da CI
çalıştırıldığını göstermez. Örnekler çalışan repo akışlarına kurulmaz.

Hata bildiriminde küçük yapay iş akışını ve beklenen/gerçek çıkış kodlarını
paylaşın. Kimlik bilgilerini veya özel kaynakları paylaşmayın. Güvenlik
açığında depoda etkinse özel güvenlik bildirimini kullanın.
Lisans: [MIT](LICENSE).
