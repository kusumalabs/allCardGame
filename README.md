# Meja Kartu

Kumpulan game kartu remi berbasis Streamlit, bisa dimainkan di HP dan laptop.
Game pertama: **Go Fish**, lawan 1 sampai 3 bot dengan tingkat Mudah, Sedang, dan Sulit.

## Menjalankan

```
pip install -r requirements.txt
streamlit run main.py
```

Untuk main di HP, sambungkan ke Wi-Fi yang sama lalu buka "Network URL" yang muncul di terminal.

## Menambah game

Di `main.py`, tambahkan satu entri di `GAMES` dan fungsi halamannya di `PAGES`.

## Aset

- Muka kartu dan joker: [Vector Playing Cards](https://github.com/notpeter/Vector-Playing-Cards)
  karya Byron Knoll dan kontributor (public domain, atau WTFPL).
- Sisi belakang kartu dibuat khusus untuk proyek ini.
