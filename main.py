"""Meja Kartu: kumpulan game kartu remi berbasis Streamlit.

Jalankan:  streamlit run main.py
Folder "assets" (gambar kartu) harus berada di sebelah file ini.
"""
import base64
import random
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent / "assets"

# =====================================================================
# KARTU
# =====================================================================
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["S", "H", "C", "D"]  # selang-seling hitam dan merah
SUIT_SYMBOL = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
RANK_NAME = {"A": "As", "J": "Jack", "Q": "Queen", "K": "King"}


def rank_of(card):
    return card[:-1]


def rank_name(rank):
    return RANK_NAME.get(rank, rank)


def card_name(card):
    return f"{rank_name(rank_of(card))}{SUIT_SYMBOL[card[-1]]}"


def sort_cards(cards):
    return sorted(cards, key=lambda c: (RANKS.index(rank_of(c)), SUITS.index(c[-1])))


@lru_cache(maxsize=None)
def card_uri(name):
    data = (ASSETS / f"{name}.webp").read_bytes()
    return "data:image/webp;base64," + base64.b64encode(data).decode()


# =====================================================================
# GO FISH: ATURAN
# =====================================================================
@dataclass
class Player:
    name: str
    is_bot: bool
    hand: list = field(default_factory=list)
    books: list = field(default_factory=list)

    def count(self, rank):
        return sum(rank_of(c) == rank for c in self.hand)

    def ranks(self):
        return sorted({rank_of(c) for c in self.hand}, key=RANKS.index)


@dataclass
class Event:
    title: str
    detail: str
    cards: list = field(default_factory=list)  # nama gambar yang ditampilkan
    kind: str = "info"  # info | hit | fish | book


# Bobot bot, dipilih dari hasil simulasi ribuan permainan
HARD_OWN, HARD_URGENT = 1.0, 0.5
NOTE_CHANCE, MEDIUM_CARELESS = 0.6, 0.55


class GoFish:
    """Seluruh aturan permainan, tanpa kode tampilan. Pemain 0 adalah manusia."""

    def __init__(self, bot_names, level, lucky_draw=True, rng=None):
        self.rng = rng or random.Random()
        self.level = level
        self.lucky_draw = lucky_draw
        self.players = [Player("Kamu", False)] + [Player(n, True) for n in bot_names]
        n = len(self.players)

        self.pool = [r + s for r in RANKS for s in SUITS]
        self.rng.shuffle(self.pool)
        self.log = []
        self.gained = set()  # kartu yang baru didapat manusia
        self.turn = self.rng.randrange(n)

        # Informasi umum: hanya hal yang bisa dilihat semua orang di meja.
        # known[p][r]  = jumlah minimal kartu r yang pasti dipegang p
        # draws[p][r]  = berapa kali p mengambil kartu sejak terbukti tak punya r
        self.known = [dict.fromkeys(RANKS, 0) for _ in range(n)]
        self.draws = [dict.fromkeys(RANKS, 99) for _ in range(n)]
        # Ingatan tidak sempurna milik bot tingkat Sedang: [(pemain, rank)]
        self.notes = [[] for _ in range(n)]
        # Permintaan bot yang gagal belum lama ini: [(target, rank)]
        self.misses = [[] for _ in range(n)]

        for _ in range(7 if n == 2 else 5):
            for p in self.players:
                p.hand.append(self.pool.pop())
        starter = self.players[self.turn].name
        self.log.append(Event("Kartu sudah dibagi", f"{starter} jalan duluan."))
        for i in range(n):
            self._collect_books(i)
        self._prepare_turn()

    # ---------- status ----------
    @property
    def over(self):
        return sum(len(p.books) for p in self.players) == len(RANKS)

    def targets(self, i):
        return [j for j, p in enumerate(self.players) if j != i and p.hand]

    # ---------- langkah ----------
    def ask(self, target, rank):
        """Pemain yang sedang jalan meminta semua kartu `rank` dari `target`."""
        me = self.turn
        asker, other = self.players[me], self.players[target]
        if self.over or target not in self.targets(me) or not asker.count(rank):
            return False
        self.gained = set()
        self.known[me][rank] = max(1, self.known[me][rank])
        self._remember(me, rank)
        label = rank_name(rank)
        question = f"{asker.name} minta {label} ke {other.name.lower() if target == 0 else other.name}"

        given = [c for c in other.hand if rank_of(c) == rank]
        self.known[target][rank] = 0
        self.draws[target][rank] = 0
        for notes in self.notes:
            if (target, rank) in notes:
                notes.remove((target, rank))

        if given:
            other.hand = [c for c in other.hand if rank_of(c) != rank]
            asker.hand += given
            self.known[me][rank] += len(given)
            if me == 0:
                self.gained = set(given)
            self.log.append(Event(
                question, f"Dapat {len(given)} kartu, jalan lagi.", sort_cards(given), "hit"))
            self._collect_books(me)
            again = True
        else:
            self.misses[me] = (self.misses[me] + [(target, rank)])[-3:]
            again = self._go_fish(me, rank, question)

        if not again:
            self.turn = (me + 1) % len(self.players)
        self._prepare_turn()
        return True

    def _draw(self, i):
        card = self.pool.pop()
        self.players[i].hand.append(card)
        for r in RANKS:
            self.draws[i][r] += 1
        if i == 0:
            self.gained = {card}
        return card

    def _go_fish(self, me, rank, question):
        who = self.players[me]
        if not self.pool:
            self.log.append(Event(question, "Nggak punya, dan tumpukan sudah habis.", [], "fish"))
            return False
        card = self._draw(me)
        lucky = self.lucky_draw and rank_of(card) == rank
        if lucky:
            self.known[me][rank] += 1
            detail = f"Go Fish! {who.name} malah dapat {card_name(card)}, jalan lagi."
        elif me == 0:
            detail = f"Go Fish! Kamu ambil {card_name(card)}."
        else:
            detail = f"Go Fish! {who.name} ambil satu kartu."
        shown = card if (lucky or me == 0) else "back-red"
        self.log.append(Event(question, detail, [shown], "fish"))
        self._collect_books(me)
        return lucky

    def _collect_books(self, i):
        p = self.players[i]
        for rank in p.ranks():
            if p.count(rank) == 4:
                p.hand = [c for c in p.hand if rank_of(c) != rank]
                p.books.append(rank)
                for k in self.known:
                    k[rank] = 0
                self.notes = [[n for n in notes if n[1] != rank] for notes in self.notes]
                self.log.append(Event(
                    f"Kwartet {rank_name(rank)}!",
                    f"{p.name} mengumpulkan keempat kartunya.",
                    [rank + s for s in SUITS], "book"))

    def _prepare_turn(self):
        """Pastikan pemain berikutnya benar-benar bisa meminta kartu."""
        while not self.over:
            p = self.players[self.turn]
            if not p.hand and self.pool:
                card = self._draw(self.turn)
                shown = card if self.turn == 0 else "back-red"
                self.log.append(Event(
                    f"Kartu {p.name.lower() if self.turn == 0 else p.name} habis",
                    "Ambil satu dari tumpukan.", [shown]))
            if p.hand and self.targets(self.turn):
                return
            if p.hand and self.pool:  # semua lawan sedang tak punya kartu
                card = self._draw(self.turn)
                shown = card if self.turn == 0 else "back-red"
                self.log.append(Event(
                    "Lawan tidak punya kartu", f"{p.name} ambil satu kartu.", [shown]))
                self._collect_books(self.turn)
            self.turn = (self.turn + 1) % len(self.players)

    # ---------- bot ----------
    def _remember(self, player, rank):
        """Bot Sedang hanya mencatat sebagian permintaan, dan cepat lupa."""
        for i, p in enumerate(self.players):
            if p.is_bot and i != player and self.rng.random() < NOTE_CHANCE:
                notes = self.notes[i]
                if (player, rank) in notes:
                    notes.remove((player, rank))
                notes.append((player, rank))
                del notes[:-4]

    def bot_move(self):
        """Bot hanya memakai kartunya sendiri dan informasi umum, tidak mengintip."""
        me = self.turn
        pick = {"Mudah": self._easy, "Sedang": self._medium, "Sulit": self._hard}[self.level]
        target, rank = pick(me)
        return self.ask(target, rank)

    def _easy(self, me):
        # Sering ngotot mengulang permintaan yang baru saja gagal
        if self.misses[me] and self.rng.random() < 0.5:
            target, rank = self.misses[me][-1]
            if target in self.targets(me) and self.players[me].count(rank):
                return target, rank
        return self.rng.choice(self.targets(me)), self.rng.choice(self.players[me].ranks())

    def _medium(self, me):
        if self.rng.random() < MEDIUM_CARELESS:  # kadang kurang fokus
            return self._easy(me)
        bot, targets = self.players[me], self.targets(me)
        for player, rank in reversed(self.notes[me]):
            if player in targets and bot.count(rank):
                return player, rank
        options = [(t, r) for t in targets for r in bot.ranks()]
        fresh = [o for o in options if o not in self.misses[me]]
        return self.rng.choice(fresh or options)

    def _hard(self, me):
        bot, best, best_score = self.players[me], None, -1
        for rank in bot.ranks():
            own = bot.count(rank)
            seen = own + sum(self.known[j][rank] for j in range(len(self.players)) if j != me)
            unseen = max(0, 4 - seen)
            # Tempat yang mungkin berisi kartu rank ini tapi belum terlihat
            slots = {}
            for j, p in enumerate(self.players):
                if j != me:
                    unknown = max(0, len(p.hand) - sum(self.known[j].values()))
                    slots[j] = min(unknown, self.draws[j][rank])
            total = len(self.pool) + sum(slots.values())
            for j in self.targets(me):
                if self.known[j][rank]:
                    chance = 1.0
                elif unseen and total:
                    chance = 1 - (1 - slots[j] / total) ** unseen
                else:
                    chance = 0.0
                # Utamakan kwartet yang hampir jadi, lalu angka yang sudah
                # diketahui lawan karena rawan direbut.
                score = chance * (1 + HARD_OWN * own) + self.rng.random() * 0.01
                if self.known[me][rank]:
                    score += chance * HARD_URGENT * own
                if score > best_score:
                    best, best_score = (j, rank), score
        return best


# =====================================================================
# TAMPILAN UMUM
# =====================================================================
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fredoka:wght@400;500;600&display=swap');
:root { --laut:#0d3b42; --dalam:#092c32; --garis:#2c6068; --krem:#fff4de; --redup:#b5cfcf;
        --kuning:#ffc24b; --w:76px; --h:calc(var(--w)*1.4524); --geser:calc(var(--w)*.31); }
@media (min-width:700px) { :root { --w:102px; } }
.stApp { background:var(--laut); color:var(--krem); }
.stApp, .stApp p, .stApp li, .stApp button, .stApp label, .stApp .stMarkdown div, .stApp .stMarkdown span, .stApp h1, .stApp h2, .stApp h3
  { font-family:'Fredoka', 'Trebuchet MS', sans-serif; }
.stApp p, .stApp li, .stApp label, .stApp h1, .stApp h2, .stApp h3 { color:var(--krem); }
[data-testid="stHeader"], [data-testid="stStatusWidget"], [data-testid="stDecoration"],
#MainMenu, footer { display:none !important; }
.block-container { max-width:860px; padding:1.1rem 1rem 2.5rem !important; }
.stApp h1 { font-size:2.3rem; font-weight:600; padding:0; line-height:1.1; }
.stApp h2 { font-size:1.35rem; font-weight:600; padding:0; }
.stApp [data-stale="true"] { opacity:1 !important; }

/* tombol */
.stApp button[kind="primary"] { background:var(--kuning); border:0; border-radius:12px; min-height:50px; }
.stApp button[kind="primary"] p { color:#2c1d00; font-weight:600; font-size:1.1rem; }
.stApp button[kind="primary"]:hover { background:#ffd27a; }
.stApp button[kind="primary"]:disabled { background:#1c4e56; }
.stApp button[kind="primary"]:disabled p { color:var(--redup); }
.stApp button[kind="secondary"] { background:var(--dalam); border:1px solid var(--garis);
  border-radius:12px; min-height:44px; color:var(--krem); }
.stApp button[kind="secondary"]:hover { border-color:var(--kuning); }
.stApp button:focus-visible { outline:3px solid var(--kuning) !important; outline-offset:2px; }
.stApp [data-testid="stButtonGroup"] button { background:var(--dalam); border:1px solid var(--garis); min-height:46px; }
.stApp [data-testid="stButtonGroup"] button p { color:var(--krem); }
.stApp [data-testid="stButtonGroup"] button:is([aria-checked="true"],[kind$="Active"]):is(*,:hover,:focus,:active)
  { background:var(--kuning) !important; border-color:var(--kuning) !important; }
.stApp [data-testid="stButtonGroup"] button[aria-checked="true"] p,
.stApp [data-testid="stButtonGroup"] button[kind$="Active"] p { color:#2c1d00; font-weight:600; }
.stApp [data-testid="stExpander"] details { background:var(--dalam); border:1px solid var(--garis); border-radius:12px; }
.stApp [data-testid="stExpander"] summary { color:var(--krem); background:transparent; }
.stApp [data-testid="stExpander"] summary:hover { color:var(--kuning); }

/* menu */
.kipas { position:relative; height:222px; overflow:hidden; }
.kipas img { position:absolute; left:50%; bottom:40px; width:108px; margin-left:-54px;
  transform-origin:50% 130%; filter:drop-shadow(0 3px 5px #0006); }
.redup { color:var(--redup) !important; }
.st-key-kartu_gofish { background:var(--dalam); border:1px solid var(--garis); border-radius:18px; padding:1rem 1.2rem 1.2rem; }

/* meja */
.meja { display:flex; gap:16px; align-items:center; background:var(--dalam); border-radius:18px;
  padding:14px; min-height:150px; }
.tumpukan { text-align:center; flex:none; width:66px; font-size:.85rem; color:var(--redup); line-height:1.25; }
.tumpukan img { width:60px; display:block; margin:0 auto 5px; filter:drop-shadow(3px 3px 0 #0005); }
.tumpukan .kosong { width:60px; height:87px; border:2px dashed var(--garis); border-radius:7px; margin:0 auto 5px; }
.kejadian { flex:1; min-width:0; }
.kejadian b { display:block; font-size:1.15rem; font-weight:600; line-height:1.25; }
.kejadian span { color:var(--redup); }
.kejadian.book b { color:var(--kuning); }
.kejadian .lembar { display:flex; gap:6px; margin-top:8px; min-height:68px; }
.kejadian .lembar img { width:47px; }
.a0 { animation:m0 .35s ease-out; } .a1 { animation:m1 .35s ease-out; }
@keyframes m0 { from { opacity:0; transform:translateY(10px); } }
@keyframes m1 { from { opacity:0; transform:translateY(10px); } }
@media (prefers-reduced-motion:reduce) { .a0,.a1 { animation:none; } }
.riwayat { font-size:.92rem; color:var(--redup); line-height:1.5; max-height:260px; overflow-y:auto; }
.riwayat b { color:var(--krem); font-weight:500; }
.giliran { margin-top:.2rem; padding-bottom:.5rem; display:flex; justify-content:space-between; align-items:baseline; gap:10px; flex-wrap:wrap; }
.giliran strong { font-size:1.2rem; font-weight:600; }

/* lawan */
.st-key-deret_lawan { flex-wrap:nowrap !important; margin-bottom:0; }
.st-key-deret_lawan > * { min-width:0 !important; flex:1 1 0 !important; }
[class*="st-key-lawan_"] button { min-height:92px !important; padding:8px 6px !important; }
.stApp [class*="st-key-lawan_"] button * { white-space:normal !important; overflow:visible !important;
  text-overflow:clip !important; overflow-wrap:anywhere; }
[class*="st-key-lawan_"] button p { font-size:.88rem; line-height:1.35; color:var(--redup); }
[class*="st-key-lawan_"] button p strong { font-size:1.08rem; color:var(--krem); font-weight:600; }
[class*="st-key-lawan_"] button:disabled { opacity:.75; }

/* kartu di tangan */
.st-key-tangan { gap:12px 10px !important; padding-top:14px; }
[class*="st-key-tangan_"] { width:auto !important; }
.stApp [class*="st-key-tangan_"] button { height:var(--h) !important; min-height:0 !important; padding:0 !important;
  border:0 !important; border-radius:6px; background-color:transparent !important; background-repeat:no-repeat !important;
  transition:transform .15s; filter:drop-shadow(0 2px 3px #0006); }
.stApp [class*="st-key-tangan_"] button p { font-size:0; }
.stApp [class*="st-key-tangan_"] button:disabled { cursor:default; }
@media (hover:hover) { .stApp [class*="st-key-tangan_"] button:not(:disabled):hover { transform:translateY(-5px); } }

/* hasil */
.hasil { display:flex; justify-content:space-between; gap:12px; background:var(--dalam); border-radius:12px;
  padding:12px 16px; margin-bottom:8px; }
.hasil.juara { outline:2px solid var(--kuning); }
.hasil span { color:var(--redup); text-align:right; }
</style>
"""


def html(text):
    st.markdown(text, unsafe_allow_html=True)


def img(name, style="", alt=None):
    alt = alt if alt is not None else ("Kartu tertutup" if name.startswith("back") else card_name(name))
    return f'<img src="{card_uri(name)}" alt="{alt}" style="{style}">'


def goto(page):
    st.session_state.page = page


def fan(cards, spread=13):
    mid = (len(cards) - 1) / 2
    return '<div class="kipas">' + "".join(
        img(c, f"transform:rotate({(i - mid) * spread}deg)") for i, c in enumerate(cards)) + "</div>"


# =====================================================================
# GO FISH: TAMPILAN
# =====================================================================
BOT_NAMES = ["Sari", "Bimo", "Tole"]
LEVELS = {
    "Mudah": "Bot asal tebak dan sering mengulang permintaan yang gagal.",
    "Sedang": "Bot ingat sebagian permintaan terakhir, tapi kadang lengah.",
    "Sulit": "Bot ingat semuanya dan menghitung peluang.",
}
SPEEDS = {"Santai": 3.0, "Normal": 2.0, "Cepat": 1.0}

RULES = """
1. Di giliranmu, pilih lawan lalu pilih angka atau gambar yang **sudah kamu pegang**.
2. Kalau lawan punya, semua kartunya pindah ke kamu dan kamu **jalan lagi**.
3. Kalau nggak punya, **Go Fish!** Kamu ambil satu kartu dari tumpukan, lalu giliran pindah.
4. Empat kartu dengan angka atau gambar sama jadi satu **kwartet** dan otomatis disisihkan.
5. Setelah 13 kwartet terkumpul, yang punya paling banyak menang.

Kartu awal: 7 lembar kalau berdua, 5 lembar kalau bertiga atau berempat. Joker tidak dipakai.
"""


def start_gofish():
    s = st.session_state
    # Widget setelan hilang dari session_state saat pindah halaman, jadi disimpan.
    if "w_bots" in s:
        s.gf_setup = dict(bots=s.w_bots, level=s.w_level, speed=s.w_speed, lucky=s.w_lucky)
    cfg = s.gf_setup
    s.gf = GoFish(BOT_NAMES[:cfg["bots"]], cfg["level"], cfg["lucky"])
    s.gf_target = None
    s.gf_rank = None
    s.page = "gofish"


def choice(label, options, default, key, **kw):
    """Segmented control yang selalu punya pilihan, walau diketuk dua kali."""
    s, backup = st.session_state, f"{key}_terakhir"
    if s.get(key) is None:
        s[key] = s.get(backup, default)

    def keep():
        if s[key] is None:
            s[key] = s[backup]
        s[backup] = s[key]

    s[backup] = s[key]
    return st.segmented_control(label, options, key=key, on_change=keep, width="stretch", **kw)


def page_gofish_setup():
    cfg = st.session_state.get("gf_setup", dict(bots=1, level="Sedang", speed="Normal", lucky=True))
    st.button("Kembali ke menu", key="back", on_click=goto, args=("menu",))
    st.markdown("# Go Fish")
    choice("Jumlah bot", [1, 2, 3], cfg["bots"], "w_bots", format_func=lambda n: f"{n} bot")
    level = choice("Tingkat kesulitan", list(LEVELS), cfg["level"], "w_level")
    html(f'<p class="redup">{LEVELS[level]}</p>')
    choice("Kecepatan bot", list(SPEEDS), cfg["speed"], "w_speed")
    st.checkbox("Jalan lagi kalau kartu dari tumpukan sama dengan yang diminta",
                value=cfg["lucky"], key="w_lucky")
    st.button("Mulai main", type="primary", width="stretch", on_click=start_gofish)
    with st.expander("Aturan main"):
        st.markdown(RULES)


def pick_target(i):
    st.session_state.gf_target = i


def pick_rank(rank):
    st.session_state.gf_rank = rank


def human_ask(target, rank):
    s = st.session_state
    if s.gf.turn == 0:
        s.gf.ask(target, rank)
    if not s.gf.players[0].count(rank):
        s.gf_rank = None


def hand_css(game, selected):
    """Gambar kartu dipasang sebagai latar tombol, satu tombol per angka."""
    me, rules = game.players[0], []
    for rank in me.ranks():
        cards = sort_cards(c for c in me.hand if rank_of(c) == rank)
        n = len(cards)
        images = ",".join(f"url({card_uri(c)})" for c in reversed(cards))
        pos = ",".join(f"calc(var(--geser)*{i}) 0" for i in reversed(range(n)))
        extra = ""
        if rank == selected:
            extra = "transform:translateY(-12px) !important;outline:3px solid var(--kuning);outline-offset:3px;"
        elif game.gained & set(cards):
            extra = "outline:2px dashed var(--kuning);outline-offset:3px;"
        rules.append(
            f".stApp .st-key-tangan_{rank} button{{width:calc(var(--w) + var(--geser)*{n - 1}) !important;"
            f"background-image:{images} !important;background-position:{pos} !important;"
            f"background-size:var(--w) var(--h) !important;{extra}}}")
    return "<style>" + "".join(rules) + "</style>"


def table_html(game):
    # Kwartet menyusul permintaan yang membuatnya, jadi keduanya ditampilkan bersama.
    event = game.log[-1]
    lead = ""
    if event.kind == "book" and len(game.log) > 1 and game.log[-2].kind in ("hit", "fish"):
        lead = f"<span>{game.log[-2].title}.</span>"
    if game.pool:
        pile = img("back-red") + f"{len(game.pool)} kartu"
    else:
        pile = '<div class="kosong"></div>habis'
    cards = "".join(img(c) for c in event.cards)
    return (f'<div class="meja"><div class="tumpukan">{pile}</div>'
            f'<div class="kejadian {event.kind} a{len(game.log) % 2}">{lead}<b>{event.title}</b>'
            f'<span>{event.detail}</span><div class="lembar">{cards}</div></div></div>')


def page_gofish():
    s = st.session_state
    game = s.get("gf")
    if game is None:
        goto("gofish_setup")
        st.rerun()
    me = game.players[0]
    my_turn = game.turn == 0 and not game.over

    if game.over:
        gofish_result(game)
        return

    targets = game.targets(0)
    if s.gf_target not in targets:
        s.gf_target = targets[0] if len(targets) == 1 else None
    if s.gf_rank and not me.count(s.gf_rank):
        s.gf_rank = None

    # Lawan
    with st.container(horizontal=True, gap="small", key="deret_lawan"):
        for i, p in enumerate(game.players[1:], 1):
            books = f"Kwartet: {', '.join(p.books)}" if p.books else "0 kwartet"
            st.button(f"**{p.name}**  \n{len(p.hand)} kartu  \n{books}", key=f"lawan_{i}", width="stretch",
                      disabled=not my_turn or i not in targets, on_click=pick_target, args=(i,))
    styles = hand_css(game, s.gf_rank if my_turn else None)
    if my_turn and s.gf_target:
        styles += (f"<style>.stApp .st-key-lawan_{s.gf_target} button{{border:2px solid var(--kuning);"
                   "background:#16505a;}</style>")
    elif not my_turn:
        styles += (f"<style>.stApp .st-key-lawan_{game.turn} button{{border:2px solid var(--krem);"
                   "opacity:1;}</style>")

    html(table_html(game))

    # Tangan pemain
    if my_turn:
        heading = "Giliranmu"
    else:
        heading = f"Giliran {game.players[game.turn].name}…"
    mine = f"Kwartetmu: {', '.join(me.books)}" if me.books else "Kamu belum punya kwartet"
    html(f'<div class="giliran"><strong>{heading}</strong><span class="redup">{mine}</span></div>')

    if my_turn:
        target, rank = s.gf_target, s.gf_rank
        if target and rank:
            label = f"Minta {rank_name(rank)} ke {game.players[target].name}"
        elif target:
            label = "Pilih kartumu dulu"
        elif rank:
            label = "Pilih lawan dulu"
        else:
            label = "Pilih lawan dan kartumu"
        st.button(label, key="minta", type="primary", width="stretch",
                  disabled=not (target and rank), on_click=human_ask, args=(target, rank))
    else:
        st.button("Tunggu sebentar", key="minta", type="primary", width="stretch", disabled=True)

    with st.container(horizontal=True, key="tangan"):
        for rank in me.ranks():
            st.button(f"{rank_name(rank)}, {me.count(rank)} kartu", key=f"tangan_{rank}",
                      disabled=not my_turn, on_click=pick_rank, args=(rank,))
    if not me.hand:
        html('<p class="redup">Kartumu sedang habis.</p>')

    with st.expander("Riwayat permainan"):
        html('<div class="riwayat">' + "<br>".join(
            f"<b>{e.title}</b> {e.detail}" for e in reversed(game.log)) + "</div>")
    with st.expander("Aturan main"):
        st.markdown(RULES)
    with st.container(horizontal=True):
        st.button("Mulai ulang", on_click=start_gofish)
        st.button("Keluar ke menu", on_click=goto, args=("menu",))
    html(styles)

    if not my_turn:
        time.sleep(SPEEDS[s.gf_setup["speed"]])
        game.bot_move()
        st.rerun()


def gofish_result(game):
    order = sorted(game.players, key=lambda p: -len(p.books))
    top = len(order[0].books)
    winners = [p for p in order if len(p.books) == top]
    me = game.players[0]
    if winners == [me]:
        title = "Kamu menang!"
    elif me in winners:
        title = "Seri!"
    else:
        title = " dan ".join(p.name for p in winners) + " menang"
    html(f'<h1 style="text-align:center;margin-top:1rem">{title}</h1>')
    books = winners[0].books if me not in winners else me.books
    html(fan([books[-1] + s for s in SUITS]))
    html("".join(
        f'<div class="hasil {"juara" if p in winners else ""}"><strong>{p.name}: {len(p.books)} kwartet</strong>'
        f'<span>{", ".join(sorted(p.books, key=RANKS.index)) or "Kosong"}</span></div>' for p in order))
    st.button("Main lagi", type="primary", width="stretch", on_click=start_gofish)
    st.button("Ganti setelan", width="stretch", on_click=goto, args=("gofish_setup",))
    st.button("Kembali ke menu", width="stretch", on_click=goto, args=("menu",))


# =====================================================================
# MENU UTAMA
# =====================================================================
# Game baru: tambahkan satu entri di sini dan halamannya di PAGES.
GAMES = [
    dict(key="gofish", name="Go Fish", page="gofish_setup",
         text="Minta kartu ke lawan dan kumpulkan kwartet sebanyak mungkin. Lawan 1 sampai 3 bot.",
         cards=["7S", "QH", "KC", "AD", "9S"]),
]


def page_menu():
    st.markdown("# Meja Kartu")
    html('<p class="redup">Pilih game yang mau dimainkan.</p>')
    for g in GAMES:
        with st.container(key=f"kartu_{g['key']}"):
            html(fan(g["cards"]))
            st.markdown(f"## {g['name']}")
            st.markdown(g["text"])
            game = st.session_state.get("gf") if g["key"] == "gofish" else None
            if game and not game.over:
                st.button("Lanjutkan permainan", key="lanjut", type="primary", width="stretch",
                          on_click=goto, args=("gofish",))
                st.button("Permainan baru", key=f"main_{g['key']}", width="stretch",
                          on_click=goto, args=(g["page"],))
            else:
                st.button(f"Main {g['name']}", key=f"main_{g['key']}", type="primary", width="stretch",
                          on_click=goto, args=(g["page"],))


PAGES = {"menu": page_menu, "gofish_setup": page_gofish_setup, "gofish": page_gofish}


def main():
    st.set_page_config(page_title="Meja Kartu", page_icon="🃏", layout="centered")
    html(CSS)
    if not (ASSETS / "AS.webp").exists():
        st.error("Folder assets tidak ditemukan. Taruh folder assets di sebelah main.py.")
        st.stop()
    page = st.session_state.setdefault("page", "menu")
    # Kunci berbeda per halaman supaya elemen halaman lama langsung bersih.
    with st.container(key=f"halaman_{page}"):
        PAGES[page]()


if __name__ == "__main__":
    main()
