import pandas as pd
import os
import json
import io
import re
import requests
import asyncio
from urllib.parse import unquote
from datetime import datetime
from zoneinfo import ZoneInfo

from functools import wraps

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    ForceReply
)

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    TypeHandler,
    ApplicationHandlerStop,
    MessageHandler,
    filters
)

from config import TOKEN, OWNER_ID


# =========================================================
# CMC TOOLS - CHECK OLT
# =========================================================
# Isi username dan password akun CMC Tools di bawah ini.
# Tidak menggunakan Environment Variables / Railway Variables.
# Jangan masukkan cookie atau XSRF token secara manual; token
# sesi akan diambil otomatis oleh requests.Session().
# =========================================================

CMC_BASE_URL = "https://cmc-tools.biznetnetworks.com"
CMC_LOGIN_URL = f"{CMC_BASE_URL}/login"
CMC_OLT_URL = (
    f"{CMC_BASE_URL}/networks/noc-tools/power-olt/ont-attenuation-all"
)
CMC_USERNAME = "ISI_USERNAME_CMC_TOOLS"
CMC_PASSWORD = "ISI_PASSWORD_CMC_TOOLS"
CMC_OLT_ID = "815"
CMC_TIMEOUT = 45


# =========================================================
# KONFIGURASI GRUP TELEGRAM
# =========================================================
# User biasa hanya dapat menggunakan bot di grup ini.
# Owner tetap dapat menggunakan bot di private chat maupun
# grup lain.
# =========================================================

ALLOWED_GROUP_IDS = [
    -1003736457164,  # ID grup lama
    -1001636360358,  # ID grup terbaru
]


# =========================================================
# GOOGLE SHEET 1 - DATA ODP
# =========================================================

URL = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vSJ534j22x_3ltjW7WSWXbH0PAAiDUiBCjlRWCFtVuYVBVx_1Scs3xkR5_QfewWeLK0tD5pfd9c63KU/"
    "pub?output=csv"
)


# =========================================================
# GOOGLE SHEET 2 - DATA CUSTOMER
# =========================================================

CUSTOMER_URL = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vSJ534j22x_3ltjW7WSWXbH0PAAiDUiBCjlRWCFtVuYVBVx_1Scs3xkR5_QfewWeLK0tD5pfd9c63KU/"
    "pub?gid=2141022117&single=true&output=csv"
)

# URL Google Apps Script Web App untuk operasi tulis Sheet Customer.
# Isi melalui Environment Variables di Railway: CUSTOMER_WRITE_URL dan CUSTOMER_WRITE_SECRET.
CUSTOMER_WRITE_URL = "https://script.google.com/macros/s/AKfycbwDBCMAfXknlYDlIeJmVhEeAGlMhuaVRUn0OIo6X6NSjZWSC0mHYKJlwuolqL8Gm3D0/exec"
CUSTOMER_WRITE_SECRET = "bumibulat12"

# Endpoint Apps Script khusus untuk mengubah kolom Port1-Port16 pada Sheet ODP.
# Isi melalui Environment Variables di Railway.
ODP_WRITE_URL = "https://script.google.com/macros/s/AKfycbw2RQ-lQtyJ4z5QTMMAvgR6PHUZPjFiVg0KxEj9gxf_6Kpi_0LT1yZ1CfHfLMVsiMZP/exec"
ODP_WRITE_SECRET = "bumidatar12"

CUSTOMER_COLUMNS = [
    "Tim", "Tanggal", "Nama", "BRIM ID", "CUST ID", "SN",
    "Layanan", "Alamat", "PN", "ODP", "Port DP", "Kabel",
    "Tikor", "Foto Rumah"
]


# =========================================================
# GOOGLE APPS SCRIPT
# =========================================================
# Tidak digunakan lagi untuk foto.
#
# Foto sekarang diambil langsung dari URL yang ada
# pada kolom "Foto Rumah" di Sheet2.
# =========================================================

PHOTO_API_URL = (
    "https://script.google.com/macros/s/"
    "AKfycbzRdHg4OpFTNSa4MY33n1NnJ5qlwRQ9r_9bm-jImqma36mBWlUwq14-rQc_VPrIvie2/"
    "exec"
)


# =========================================================
# API KEY
# =========================================================
# Dipertahankan sesuai konfigurasi Anda.
# Saat ini tidak diperlukan untuk mengambil foto karena
# foto diambil langsung dari URL pada Sheet.
# =========================================================

API_KEY = ""  # Tidak digunakan; TOKEN dibaca dari config.py


# =========================================================
# USERS.JSON
# =========================================================

BASE_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

USERS_FILE = os.path.join(
    BASE_DIR,
    "users.json"
)


# =========================================================
# CACHE
# =========================================================

cached_df = None
cached_customer_df = None

# =========================================================
# KONFIGURASI ALERT OTOMATIS
# =========================================================
# Alert dikirim ke kedua grup Telegram yang sudah dikonfigurasi.
# Pemeriksaan dilakukan setiap 10 detik.
ALERT_STATE_FILE = os.path.join(BASE_DIR, "alert_state.json")
ALERT_CHECK_INTERVAL = 10

# Semua kolom ini harus terisi agar baris dianggap sebagai
# data customer baru yang sudah lengkap.
CUSTOMER_REQUIRED_COLUMNS = [
    "Tim", "Tanggal", "Nama", "BRIM ID", "CUST ID", "SN",
    "Layanan", "Alamat", "PN", "ODP", "Port DP", "Kabel",
    "Tikor", "Foto Rumah"
]

ODP_PORT_COLUMNS = [f"Port{i}" for i in range(1, 17)]


# =========================================================
# LOAD USERS
# =========================================================

def load_users():

    users = {}

    try:

        owner_id = str(
            int(OWNER_ID)
        )

        users[owner_id] = 2

    except (
        ValueError,
        TypeError
    ):

        print(
            "OWNER_ID tidak valid."
        )


    if not os.path.exists(
        USERS_FILE
    ):

        try:

            save_users(
                users
            )

            print(
                "users.json dibuat."
            )

        except Exception as e:

            print(
                "Gagal membuat users.json:",
                e
            )

        return users


    try:

        with open(
            USERS_FILE,
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(
                f
            )


        if isinstance(
            data,
            dict
        ):

            for user_id, level in data.items():

                try:

                    user_id = str(
                        int(user_id)
                    )

                    level = int(
                        level
                    )

                    if level < 1:
                        level = 1

                    if level > 2:
                        level = 2

                    users[user_id] = level

                except (
                    ValueError,
                    TypeError
                ):

                    print(
                        f"Data user tidak valid: "
                        f"{user_id} -> {level}"
                    )


        elif isinstance(
            data,
            list
        ):

            for user_id in data:

                try:

                    user_id = str(
                        int(user_id)
                    )

                    users[user_id] = 1

                except (
                    ValueError,
                    TypeError
                ):

                    print(
                        f"ID user tidak valid: {user_id}"
                    )


    except Exception as e:

        print(
            "Gagal membaca users.json:",
            e
        )


    try:

        users[
            str(int(OWNER_ID))
        ] = 2

    except (
        ValueError,
        TypeError
    ):

        pass


    return users


# =========================================================
# SAVE USERS
# =========================================================

def save_users(users):

    try:

        normalized_users = {}


        if isinstance(
            users,
            dict
        ):

            for user_id, level in users.items():

                try:

                    user_id = str(
                        int(user_id)
                    )

                    level = int(
                        level
                    )

                    if level < 1:
                        level = 1

                    if level > 2:
                        level = 2

                    normalized_users[
                        user_id
                    ] = level

                except (
                    ValueError,
                    TypeError
                ):

                    print(
                        f"User tidak valid: {user_id}"
                    )


        else:

            for user_id in users:

                try:

                    normalized_users[
                        str(int(user_id))
                    ] = 1

                except (
                    ValueError,
                    TypeError
                ):

                    print(
                        f"User tidak valid: {user_id}"
                    )


        normalized_users[
            str(int(OWNER_ID))
        ] = 2


        with open(
            USERS_FILE,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                normalized_users,
                f,
                indent=4
            )


        print(
            f"users.json berhasil disimpan: "
            f"{normalized_users}"
        )


    except Exception as e:

        print(
            "Gagal menyimpan users.json:",
            e
        )


# =========================================================
# GET USER LEVEL
# =========================================================

def get_user_level(user_id):

    try:

        user_id = str(
            int(user_id)
        )

    except (
        ValueError,
        TypeError
    ):

        return 0


    try:

        if int(user_id) == int(
            OWNER_ID
        ):

            return 2

    except (
        ValueError,
        TypeError
    ):

        pass


    users = load_users()

    return int(
        users.get(
            user_id,
            0
        )
    )


# =========================================================
# IS ALLOWED
# =========================================================

def is_allowed(user_id):

    return (
        get_user_level(
            user_id
        ) >= 1
    )


# =========================================================
# IS LEVEL 2
# =========================================================

def is_level2(user_id):

    return (
        get_user_level(
            user_id
        ) >= 2
    )


# =========================================================
# IS OWNER
# =========================================================

def is_owner(user_id):

    try:

        return (
            int(user_id)
            ==
            int(OWNER_ID)
        )

    except (
        ValueError,
        TypeError
    ):

        return False


# =========================================================
# GLOBAL CHAT ACCESS GUARD
# =========================================================

async def chat_access_guard(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """
    Membatasi penggunaan bot berdasarkan lokasi chat.

    OWNER:
        - Boleh menggunakan bot di private chat.
        - Boleh menggunakan bot di grup mana pun.

    USER BIASA:
        - Hanya boleh menggunakan bot di ALLOWED_GROUP_IDS.
        - Private chat dan grup lain diblokir.

    Guard ini dipasang sebagai handler paling awal sehingga
    semua command dan callback ikut terkena pembatasan.
    """

    user = update.effective_user
    chat = update.effective_chat

    if not user or not chat:
        raise ApplicationHandlerStop

    # Owner bebas menggunakan bot di chat mana pun.
    if is_owner(user.id):
        return

    level = get_user_level(user.id)

    # User Level 2 boleh membuka sesi /inputdatek melalui japri.
    # Di private chat, update lain tetap diblokir kecuali:
    # /inputdatek, /selesai, /batal, atau foto saat sesi aktif.
    if chat.type == "private" and level >= 2:
        message = update.effective_message
        text_value = (message.text or "").strip().split() if message and message.text else []
        command = text_value[0].split("@", 1)[0].lower() if text_value else ""
        datek_active = bool(context.user_data.get("inputdatek_active"))

        allowed_private_command = command in {"/inputdatek", "/selesai", "/batal"}
        allowed_private_photo = bool(message and message.photo and datek_active)

        if allowed_private_command or allowed_private_photo:
            return

    # User selain owner hanya dapat menggunakan bot di grup yang
    # diizinkan, kecuali akses terbatas /inputdatek di private di atas.
    if chat.id not in ALLOWED_GROUP_IDS:
        print(
            f"[CHAT BLOCKED] "
            f"USER_ID={user.id} "
            f"USERNAME=@{user.username} "
            f"CHAT_ID={chat.id} "
            f"CHAT_TYPE={chat.type}"
        )
        raise ApplicationHandlerStop


# =========================================================
# ACCESS DECORATOR
# =========================================================

def access_required(func):

    @wraps(func)
    async def wrapper(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE
    ):

        user = update.effective_user

        if not user:
            return


        level = get_user_level(
            user.id
        )


        print(
            f"[ACCESS CHECK] "
            f"ID={user.id} "
            f"Username=@{user.username} "
            f"Level={level}"
        )


        if level < 1:

            if update.message:

                await update.message.reply_text(
                    "⛔️ AKSES DITOLAK\n\n"
                    "Anda belum terdaftar sebagai pengguna bot.\n\n"
                    "Silakan ketik /myid lalu hubungi owner "
                    "untuk mendapatkan akses."
                )

            return


        return await func(
            update,
            context
        )


    return wrapper


# =========================================================
# LEVEL 2 DECORATOR
# =========================================================

def level2_required(func):

    @wraps(func)
    async def wrapper(
        update: Update,
        context: ContextTypes.DEFAULT_TYPE
    ):

        user = update.effective_user

        if not user:
            return


        level = get_user_level(
            user.id
        )


        print(
            f"[LEVEL 2 CHECK] "
            f"ID={user.id} "
            f"Username=@{user.username} "
            f"Level={level}"
        )


        if level < 2:

            if update.message:

                await update.message.reply_text(
                    "⛔️ AKSES DITOLAK\n\n"
                    "Menu /cari hanya dapat digunakan "
                    "oleh user Level 2."
                )

            return


        return await func(
            update,
            context
        )


    return wrapper


# =========================================================
# NORMALIZE
# =========================================================

def normalize(text):

    return str(
        text
    ).strip().upper()


def normalize_phone(value):
    """Normalisasi satu nomor PN: hanya digit; awalan 0 dan 62 dianggap setara."""
    digits = re.sub(r"\D", "", str(value or ""))
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    return digits


def normalize_phone_list(value):
    """Pisahkan beberapa nomor PN dalam satu sel, lalu normalisasi satu per satu."""
    if value is None:
        return []

    raw = str(value).strip()
    if not raw or raw.lower() in {"nan", "none", "null"}:
        return []

    # PN dapat berisi beberapa nomor yang dipisahkan /, koma, titik koma,
    # baris baru, atau kata 'atau'. Jangan gabungkan digit antar nomor.
    parts = re.split(r"\s*(?:/|,|;|\n|\batau\b)\s*", raw, flags=re.IGNORECASE)
    return [number for part in parts if (number := normalize_phone(part))]


# =========================================================
# HITUNG JUMLAH CUSTOMER ODP
# =========================================================

def count_customer(row):
    total = 0

    for port in [
        "Port1", "Port2", "Port3", "Port4", "Port5", "Port6", "Port7", "Port8", "Port9", "Port10", "Port11", "Port12", "Port13", "Port14", "Port15", "Port16"
    ]:
        value = row.get(port, "")

        if value is None:
            continue

        value = str(value).strip()

        if not value or value.lower() in ["nan", "none", "-", "--"]:
            continue

        total += 1

    return total


# =========================================================
# GET DATA ODP
# =========================================================

def get_data():

    global cached_df

    if cached_df is None:

        cached_df = pd.read_csv(
            URL,
            dtype={
                "PIN": str,
                "Port1": str,
                "Port2": str,
                "Port3": str,
                "Port4": str,
                "Port5": str,
                "Port6": str,
                "Port7": str,
                "Port8": str,
                "Port9": str,
                "Port10": str,
                "Port11": str,
                "Port12": str,
                "Port13": str,
                "Port14": str,
                "Port15": str,
                "Port16": str
            }
        )

        cached_df = cached_df.fillna("")


    return cached_df


# =========================================================
# GET DATA CUSTOMER
# =========================================================

def get_customer_data():

    global cached_customer_df

    if cached_customer_df is None:

        cached_customer_df = pd.read_csv(
            CUSTOMER_URL,
            dtype=str
        ).fillna("")


    return cached_customer_df


# =========================================================
# AUTO REFRESH
# =========================================================

async def refresh_data(
    context: ContextTypes.DEFAULT_TYPE
):

    global cached_df
    global cached_customer_df


    # -----------------------------------------------------
    # REFRESH ODP
    # -----------------------------------------------------

    try:

        cached_df = pd.read_csv(
            URL,
            dtype={
                "PIN": str,
                "Port1": str,
                "Port2": str,
                "Port3": str,
                "Port4": str,
                "Port5": str,
                "Port6": str,
                "Port7": str,
                "Port8": str,
                "Port9": str,
                "Port10": str,
                "Port11": str,
                "Port12": str,
                "Port13": str,
                "Port14": str,
                "Port15": str,
                "Port16": str
            }
        ).fillna("")


        print(
            "Data ODP berhasil di-refresh"
        )

    except Exception as e:

        print(
            "Gagal refresh data ODP:",
            e
        )


    # -----------------------------------------------------
    # REFRESH CUSTOMER
    # -----------------------------------------------------

    try:

        cached_customer_df = pd.read_csv(
            CUSTOMER_URL,
            dtype=str
        ).fillna("")


        print(
            "Data Customer berhasil di-refresh"
        )

    except Exception as e:

        print(
            "Gagal refresh data Customer:",
            e
        )


# =========================================================
# MY ID
# =========================================================

async def myid(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if not user:
        return


    await update.message.reply_text(
        f"🆔 TELEGRAM ID ANDA\n\n"
        f"ID: `{user.id}`\n\n"
        f"Username: "
        f"@{user.username if user.username else '-'}",
        parse_mode="Markdown"
    )


# =========================================================
# START
# =========================================================

@access_required
async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    await update.message.reply_text(
        "Bot ODP Biznet\n\n"
        "BOT dibuat sekedar untuk membantu pekerjaan. "
        "Maaf jika Bot sering mengalami kendala, "
        "jangan cari yang tidak ada :)\n\n"
        "/menu\n"
        "/info <ODP>\n"
        "/cari <RK>\n"
        "/piu <PIU>\n"
        "/hist <Nama/SN/BRIM ID/CUST ID/No Telpon/WA>\n"
        "/checkolt <port> - cek ONT pada port OLT, contoh: /checkolt 0/1/3\n"
        "/inputdatek - kirim foto dokumentasi ke topic DATEK (owner/user level 2)"
    )


# =========================================================
# INFO ODP
# =========================================================

@access_required
async def info(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not context.args:
        await update.message.reply_text(
            "Format: /info <Nama ODP>\n"
            "Contoh: /info GPK020101"
        )
        return

    nama_odp = context.args[0]
    df = get_data()

    mask = (
        df["Nama ODP"]
        .astype(str)
        .apply(normalize)
        == normalize(nama_odp)
    )

    hasil = df[mask]

    if hasil.empty:
        await update.message.reply_text("ODP tidak ditemukan.")
        return

    row = hasil.iloc[0]
    jumlah_cust = count_customer(row)

    pesan = f"""
📌 INFO ODP

Nama ODP    : {row.get('Nama ODP', '-')}
RK          : {row.get('RK', '-')}
IP OLT      : {row.get('IP OLT', '-')}
PIU         : {row.get('PIU', '-')}
Lokasi      : {row.get('Lokasi', '-')}

Jumlah Customer : {jumlah_cust}

Port1       : {row.get('Port1', '-')}
Port2       : {row.get('Port2', '-')}
Port3       : {row.get('Port3', '-')}
Port4       : {row.get('Port4', '-')}
Port5       : {row.get('Port5', '-')}
Port6       : {row.get('Port6', '-')}
Port7       : {row.get('Port7', '-')}
Port8       : {row.get('Port8', '-')}
Port9       : {row.get('Port9', '-')}
Port10      : {row.get('Port10', '-')}
Port11      : {row.get('Port11', '-')}
Port12      : {row.get('Port12', '-')}
Port13      : {row.get('Port13', '-')}
Port14      : {row.get('Port14', '-')}
Port15      : {row.get('Port15', '-')}
Port16      : {row.get('Port16', '-')}
"""

    await update.message.reply_text(pesan)


# =========================================================
# BUILD CARI RESULT
# =========================================================

def build_cari_result(
    df,
    rk
):

    mask = (
        df["RK"]
        .astype(str)
        .apply(normalize)
        ==
        normalize(rk)
    )

    return df[mask]


# =========================================================
# PAGINATION DETAIL RK DAN PIU
# =========================================================

ODP_PER_PAGE = 5


def build_odp_pagination_keyboard(kind, owner_id, page, total_pages):
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(
            "⬅️ Prev",
            callback_data=f"odp_page:{kind}:{owner_id}:{page - 1}"
        ))
    if page < total_pages - 1:
        navigation.append(InlineKeyboardButton(
            "Next ➡️",
            callback_data=f"odp_page:{kind}:{owner_id}:{page + 1}"
        ))
    return InlineKeyboardMarkup([navigation]) if navigation else None


def build_cari_message(hasil, rk, page=0):
    first = hasil.iloc[0]
    total_cust = sum(count_customer(row) for _, row in hasil.iterrows())
    total_pages = max(1, (len(hasil) + ODP_PER_PAGE - 1) // ODP_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    start = page * ODP_PER_PAGE
    page_hasil = hasil.iloc[start:start + ODP_PER_PAGE]

    list_text = ""
    for _, row in page_hasil.iterrows():
        nama_odp = str(row.get("Nama ODP", "-")).strip()
        piu_name = str(row.get("PIU", "-")).strip()
        jumlah_cust = count_customer(row)
        list_text += (
            f"- {nama_odp}\n"
            f"  PIU         : {piu_name}\n"
            f"  Jumlah Customer : {jumlah_cust}\n\n"
        )

    start_number = start + 1
    end_number = min(start + len(page_hasil), len(hasil))
    return (
        f"📍 Detail RK {rk.upper()}\n\n"
        f"PIN      : {first.get('PIN', '-')}\n"
        f"Backbone : {first.get('Backbone', '-')}\n"
        f"Mcore    : {first.get('Mcore', '-')}\n"
        f"Tikor    : {first.get('Tikor', '-')}\n"
        f"Total ODP  : {len(hasil)}\n"
        f"Total Customer : {total_cust}\n"
        f"Menampilkan ODP : {start_number}-{end_number}\n"
        f"Halaman : {page + 1}/{total_pages}\n\n"
        "List ODP:\n\n"
        + list_text
    )


@level2_required
async def cari(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return

    if not context.args:
        await message.reply_text("Format: /cari <RK>\nContoh: /cari GPK0")
        return

    rk = context.args[0].strip()
    if not rk:
        await message.reply_text("❌ RK tidak boleh kosong.")
        return

    try:
        hasil = build_cari_result(get_data(), rk)
    except Exception as e:
        print("Gagal mengambil data ODP:", e)
        await message.reply_text("❌ Gagal membaca data ODP.")
        return

    if hasil.empty:
        await message.reply_text("❌ RK tidak ditemukan.")
        return

    total_pages = max(1, (len(hasil) + ODP_PER_PAGE - 1) // ODP_PER_PAGE)
    context.user_data["odp_page_session"] = {"kind": "rk", "key": rk}
    text = build_cari_message(hasil, rk, 0)
    markup = build_odp_pagination_keyboard("rk", user.id, 0, total_pages)

    chat = update.effective_chat
    if chat and chat.type != "private":
        try:
            await message.reply_text("🔐 Hasil pencarian dikirim ke private chat Anda.")
            await context.bot.send_message(
                chat_id=user.id, text=text, reply_markup=markup
            )
        except Exception as e:
            print(f"[CARI] Gagal mengirim hasil/halaman ke private chat User={user.id}: {e}")
            await message.reply_text(
                "⚠️ Saya tidak dapat mengirim hasil ke private chat Anda.\n"
                "Silakan buka private chat bot lalu tekan /start, kemudian ulangi /cari."
            )
        return

    await message.reply_text(text, reply_markup=markup)


# =========================================================
# BUILD PIU RESULT DAN MESSAGE
# =========================================================

def build_piu_result(df, piu):
    mask = (
        df["PIU"].astype(str).apply(normalize) == normalize(piu)
    )
    return df[mask]


def build_piu_message(hasil, piu, page=0):
    total_cust = sum(count_customer(row) for _, row in hasil.iterrows())
    total_pages = max(1, (len(hasil) + ODP_PER_PAGE - 1) // ODP_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    start = page * ODP_PER_PAGE
    page_hasil = hasil.iloc[start:start + ODP_PER_PAGE]

    list_text = ""
    for _, row in page_hasil.iterrows():
        nama_odp = str(row.get("Nama ODP", "-")).strip()
        rk = str(row.get("RK", "-")).strip()
        jumlah_cust = count_customer(row)
        list_text += (
            f"- {nama_odp}\n"
            f"  RK          : {rk}\n"
            f"  Jumlah Customer : {jumlah_cust}\n\n"
        )

    start_number = start + 1
    end_number = min(start + len(page_hasil), len(hasil))
    return (
        f"📍 Detail PIU {piu.upper()}\n\n"
        f"Total ODP  : {len(hasil)}\n"
        f"Total Customer : {total_cust}\n"
        f"Menampilkan ODP : {start_number}-{end_number}\n"
        f"Halaman : {page + 1}/{total_pages}\n\n"
        "List ODP:\n\n"
        + list_text
    )


@access_required
async def piu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return

    if not context.args:
        await message.reply_text(
            "Format: /piu <PIU>\n\nContoh:\n/piu 0/1/4"
        )
        return

    piu_name = context.args[0].strip()
    if not piu_name:
        await message.reply_text("❌ PIU tidak boleh kosong.")
        return

    try:
        hasil = build_piu_result(get_data(), piu_name)
    except Exception as e:
        print("Gagal mengambil data ODP:", e)
        await message.reply_text("❌ Gagal membaca data ODP.")
        return

    if hasil.empty:
        await message.reply_text(
            f"❌ PIU `{piu_name}` tidak ditemukan.",
            parse_mode="Markdown"
        )
        return

    total_pages = max(1, (len(hasil) + ODP_PER_PAGE - 1) // ODP_PER_PAGE)
    context.user_data["odp_page_session"] = {"kind": "piu", "key": piu_name}
    text = build_piu_message(hasil, piu_name, 0)
    markup = build_odp_pagination_keyboard("piu", user.id, 0, total_pages)
    await message.reply_text(text, reply_markup=markup)


async def odp_page_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return

    try:
        _, kind, owner_id, page = query.data.split(":")
        owner_id = int(owner_id)
        page = int(page)
    except (ValueError, TypeError):
        await query.answer("❌ Tombol tidak valid.", show_alert=True)
        return

    user = query.from_user
    if user.id != owner_id:
        await query.answer("⛔️ Tombol ini bukan untuk Anda.", show_alert=True)
        return

    session = context.user_data.get("odp_page_session") or {}
    expected_kind = "rk" if kind == "rk" else "piu"
    if session.get("kind") != expected_kind or not session.get("key"):
        await query.answer("❌ Sesi pagination sudah berakhir. Jalankan ulang command.", show_alert=True)
        return

    try:
        df = get_data()
        key = session["key"]
        hasil = build_cari_result(df, key) if kind == "rk" else build_piu_result(df, key)
    except Exception as e:
        print("[ODP PAGE] Gagal membaca data:", e)
        await query.answer("❌ Gagal membaca data ODP.", show_alert=True)
        return

    if hasil.empty:
        await query.answer("❌ Data tidak ditemukan.", show_alert=True)
        return

    total_pages = max(1, (len(hasil) + ODP_PER_PAGE - 1) // ODP_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    text = (
        build_cari_message(hasil, key, page)
        if kind == "rk"
        else build_piu_message(hasil, key, page)
    )
    markup = build_odp_pagination_keyboard(kind, user.id, page, total_pages)
    await query.answer()
    try:
        await query.edit_message_text(text=text, reply_markup=markup)
    except Exception as e:
        print("[ODP PAGE] Gagal memperbarui halaman:", e)


# =========================================================
# BUILD HIST RESULT
# =========================================================

def build_hist_result(df, keyword):
    keyword_normalized = normalize(keyword)
    keyword_phone = normalize_phone(keyword)

    mask_nama = df["Nama"].astype(str).str.upper().str.contains(
        keyword_normalized, regex=False, na=False
    )
    mask_sn = df["SN"].astype(str).str.strip().str.upper() == keyword_normalized
    mask_brim = df["BRIM ID"].astype(str).str.strip().str.upper() == keyword_normalized
    mask_cust = df["CUST ID"].astype(str).str.strip().str.upper() == keyword_normalized

    # Abaikan +, spasi, dan tanda hubung. Satu sel PN dapat berisi
    # beberapa nomor (contoh: 0852... / 0852...), sehingga setiap nomor
    # harus dinormalisasi dan dicocokkan secara terpisah.
    if "PN" in df.columns and keyword_phone:
        mask_pn = df["PN"].apply(
            lambda value: any(
                keyword_phone in phone
                for phone in normalize_phone_list(value)
            )
        )
    else:
        mask_pn = pd.Series(False, index=df.index)

    return df[mask_nama | mask_sn | mask_brim | mask_cust | mask_pn]


# HIST SESSION / PAGINATION
# =========================================================

HIST_PER_PAGE = 5


def build_hist_keyboard(hasil, owner_id, page=0):
    keyboard = []
    start = page * HIST_PER_PAGE
    end = start + HIST_PER_PAGE

    for index, row in hasil.iloc[start:end].iterrows():
        nama = str(row.get("Nama", "-")).strip() or "Nama tidak tersedia"
        cust_id = str(row.get("CUST ID", "-")).strip() or "CUST ID kosong"
        keyboard.append([
            InlineKeyboardButton(
                f"👤 {nama} | {cust_id}",
                callback_data=f"hist_detail:{owner_id}:{index}"
            )
        ])

    total_pages = max(1, (len(hasil) + HIST_PER_PAGE - 1) // HIST_PER_PAGE)
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(
            "⬅️ Prev", callback_data=f"hist_page:{owner_id}:{page - 1}"
        ))
    if page < total_pages - 1:
        navigation.append(InlineKeyboardButton(
            "Next ➡️", callback_data=f"hist_page:{owner_id}:{page + 1}"
        ))
    if navigation:
        keyboard.append(navigation)
    return keyboard


def build_hist_list_message(hasil, keyword, owner_id, page=0):
    total = len(hasil)
    total_pages = max(1, (total + HIST_PER_PAGE - 1) // HIST_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    start_number = page * HIST_PER_PAGE + 1
    end_number = min(start_number + HIST_PER_PAGE - 1, total)

    text = (
        "🔎 HASIL PENCARIAN CUSTOMER\n\n"
        f"Keyword : {keyword}\n"
        f"Ditemukan : {total} data\n"
        f"Menampilkan : {start_number}-{end_number}\n"
        f"Halaman : {page + 1}/{total_pages}\n\n"
        "Silakan pilih customer:"
    )
    return text, InlineKeyboardMarkup(build_hist_keyboard(hasil, owner_id, page))


# =========================================================
# HIST CUSTOMER
# =========================================================

@access_required
async def hist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.message
    if not user or not message:
        return

    if not context.args:
        await message.reply_text(
            "🔎 PENCARIAN CUSTOMER\n\n"
            "Format:\n"
            "/hist <kata pencarian>\n\n"
            "Pencarian berdasarkan:\n"
            "• Nama → sebagian nama\n"
            "• SN → sama persis\n"
            "• BRIM ID → sama persis\n"
            "• CUST ID → sama persis\n"
            "• No Telpon/WA → seluruh atau sebagian nomor telepon/WhatsApp\n"
            "  Spasi, +, dan tanda hubung diabaikan; +62 dan 62 dapat digunakan.\n\n"
            "Contoh:\n"
            "/hist budi\n"
            "/hist ZTE123456\n"
            "/hist BRM123456\n"
            "/hist CUST123456\n"
            "/hist +628123456789\n"
            "/hist 8123456"
        )
        return

    keyword = " ".join(context.args).strip()
    if not keyword:
        await message.reply_text("❌ Kata pencarian tidak boleh kosong.")
        return

    try:
        df = get_customer_data()
    except Exception as e:
        print("Gagal mengambil data customer:", e)
        await message.reply_text("❌ Gagal membaca data Customer dari Google Sheet.")
        return

    wajib = ["Nama", "SN", "BRIM ID", "CUST ID", "Foto Rumah", "PN"]
    missing = [c for c in wajib if c not in df.columns]
    if missing:
        await message.reply_text(
            "❌ Kolom berikut tidak ditemukan di Sheet2:\n\n" + "\n".join(missing)
        )
        return

    hasil = build_hist_result(df, keyword)
    if hasil.empty:
        await message.reply_text(
            "❌ DATA CUSTOMER TIDAK DITEMUKAN\n\n"
            f"Pencarian: {keyword}"
        )
        return

    context.user_data["hist_owner_id"] = int(user.id)
    context.user_data["hist_keyword"] = keyword
    context.user_data["hist_page"] = 0
    context.user_data["hist_indexes"] = [int(i) for i in hasil.index]

    text, markup = build_hist_list_message(hasil, keyword, user.id, 0)
    await message.reply_text(text, reply_markup=markup)


# =========================================================
# GOOGLE DRIVE URL
# =========================================================

def convert_google_drive_url(
    url
):
    """
    Mengubah berbagai format link Google Drive
    menjadi URL download yang dapat diakses Python.
    """

    if not url:
        return None


    url = str(
        url
    ).strip()


    if not url:
        return None


    # -----------------------------------------------------
    # Jika sudah URL langsung
    # -----------------------------------------------------

    if (
        "drive.google.com/uc?" in url
        or
        "googleusercontent.com" in url
    ):

        return url


    # -----------------------------------------------------
    # Format:
    # https://drive.google.com/file/d/FILE_ID/view
    # -----------------------------------------------------

    match = re.search(
        r"/file/d/([a-zA-Z0-9_-]+)",
        url
    )


    if match:

        file_id = match.group(1)

        return (
            "https://drive.google.com/uc"
            f"?export=download&id={file_id}"
        )


    # -----------------------------------------------------
    # Format:
    # https://drive.google.com/open?id=FILE_ID
    # -----------------------------------------------------

    match = re.search(
        r"[?&]id=([a-zA-Z0-9_-]+)",
        url
    )


    if match:

        file_id = match.group(1)

        return (
            "https://drive.google.com/uc"
            f"?export=download&id={file_id}"
        )


    # -----------------------------------------------------
    # Format:
    # https://drive.google.com/uc?id=FILE_ID
    # -----------------------------------------------------

    match = re.search(
        r"drive\.google\.com/uc.*?[?&]id=([a-zA-Z0-9_-]+)",
        url
    )


    if match:

        file_id = match.group(1)

        return (
            "https://drive.google.com/uc"
            f"?export=download&id={file_id}"
        )


    # -----------------------------------------------------
    # Jika bukan Google Drive
    # -----------------------------------------------------
    # Anggap sebagai URL gambar biasa.
    # -----------------------------------------------------

    if (
        url.startswith("http://")
        or
        url.startswith("https://")
    ):

        return url


    return None


# =========================================================
# DOWNLOAD FOTO DARI URL
# =========================================================

def get_customer_photo_from_url(
    photo_url
):

    if not photo_url:

        print(
            "[PHOTO] Foto Rumah kosong."
        )

        return None


    photo_url = str(
        photo_url
    ).strip()


    if not photo_url:

        print(
            "[PHOTO] Foto Rumah kosong."
        )

        return None


    print(
        "[PHOTO] URL asli:"
    )

    print(
        photo_url
    )


    download_url = (
        convert_google_drive_url(
            photo_url
        )
    )


    if not download_url:

        print(
            "[PHOTO] URL tidak valid."
        )

        return None


    print(
        "[PHOTO] URL download:"
    )

    print(
        download_url
    )


    try:

        response = requests.get(
            download_url,
            timeout=60,
            allow_redirects=True,
            stream=True,
            headers={
                "User-Agent":
                "Mozilla/5.0"
            }
        )


        print(
            "[PHOTO] HTTP:",
            response.status_code
        )


        if response.status_code != 200:

            print(
                "[PHOTO] Gagal download."
            )

            print(
                "[PHOTO] Response:",
                response.text[:500]
            )

            return None


        # -------------------------------------------------
        # Baca content type
        # -------------------------------------------------

        content_type = (
            response.headers
            .get(
                "Content-Type",
                ""
            )
            .lower()
            .split(
                ";",
                1
            )[0]
            .strip()
        )


        print(
            "[PHOTO] Content-Type:",
            content_type
        )


        # -------------------------------------------------
        # BACA BYTES
        # -------------------------------------------------

        image_bytes = response.content


        if not image_bytes:

            print(
                "[PHOTO] File kosong."
            )

            return None


        print(
            "[PHOTO] Ukuran:",
            len(image_bytes),
            "bytes"
        )


        # -------------------------------------------------
        # CEK APAKAH GOOGLE MENGEMBALIKAN HTML
        # -------------------------------------------------

        first_bytes = image_bytes[:100].lower()


        if (
            b"<html" in first_bytes
            or
            b"<!doctype" in first_bytes
        ):

            print(
                "[PHOTO] Google mengembalikan HTML, "
                "bukan file gambar."
            )

            return None


        # -------------------------------------------------
        # TENTUKAN MIME
        # -------------------------------------------------

        if content_type.startswith(
            "image/"
        ):

            mime_type = content_type

        else:

            # Coba deteksi dari magic bytes

            if image_bytes.startswith(
                b"\x89PNG"
            ):

                mime_type = "image/png"

            elif image_bytes.startswith(
                b"\xff\xd8\xff"
            ):

                mime_type = "image/jpeg"

            elif image_bytes.startswith(
                b"GIF8"
            ):

                mime_type = "image/gif"

            elif (
                len(image_bytes) >= 12
                and
                image_bytes[:4] == b"RIFF"
                and
                image_bytes[8:12] == b"WEBP"
            ):

                mime_type = "image/webp"

            else:

                mime_type = "image/jpeg"


        # -------------------------------------------------
        # EXTENSION
        # -------------------------------------------------

        if mime_type == "image/png":

            extension = "png"

        elif mime_type == "image/webp":

            extension = "webp"

        elif mime_type == "image/gif":

            extension = "gif"

        else:

            mime_type = "image/jpeg"

            extension = "jpg"


        print(
            "[PHOTO] Foto berhasil di-download."
        )

        print(
            "[PHOTO] MIME:",
            mime_type
        )

        print(
            "[PHOTO] Extension:",
            extension
        )


        return (
            image_bytes,
            mime_type,
            extension
        )


    except requests.exceptions.Timeout:

        print(
            "[PHOTO] Timeout saat download foto."
        )

        return None


    except requests.exceptions.RequestException as e:

        print(
            "[PHOTO] Request error:",
            e
        )

        return None


    except Exception as e:

        print(
            "[PHOTO] Error:",
            e
        )

        return None


# =========================================================
# BUILD CUSTOMER DETAIL
# =========================================================

def build_customer_detail(
    row
):

    return (
        "👤 DETAIL CUSTOMER\n\n"

        f"Tim        : {row.get('Tim', '-')}\n"
        f"Tanggal    : {row.get('Tanggal', '-')}\n"
        f"Nama       : {row.get('Nama', '-')}\n"
        f"BRIM ID    : {row.get('BRIM ID', '-')}\n"
        f"CUST ID    : {row.get('CUST ID', '-')}\n"
        f"SN         : {row.get('SN', '-')}\n"
        f"Layanan    : {row.get('Layanan', '-')}\n"
        f"Alamat     : {row.get('Alamat', '-')}\n"
        f"No.Telp/WA : {row.get('PN', '-')}\n"
        f"ODP        : {row.get('ODP', '-')}\n"
        f"Port DP    : {row.get('Port DP', '-')}\n"
        f"Kabel      : {row.get('Kabel', '-')}\n"
        f"Tikor      : {row.get('Tikor', '-')}\n"
    )


# =========================================================
# BACK BUTTON
# =========================================================

def build_hist_back_keyboard(owner_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "⬅️ Kembali ke List Customer",
            callback_data=f"hist_back:{owner_id}"
        )]
    ])


# =========================================================
# HIST DETAIL
# =========================================================

async def hist_detail_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return

    user = query.from_user
    try:
        parts = query.data.split(":")
        if len(parts) != 3:
            raise ValueError
        owner_id = int(parts[1])
        index = int(parts[2])
    except (ValueError, TypeError):
        await query.answer("❌ Tombol tidak valid.", show_alert=True)
        return

    if int(user.id) != owner_id or context.user_data.get("hist_owner_id") != int(user.id):
        await query.answer("⛔️ Tombol ini bukan untuk Anda.", show_alert=True)
        return

    await query.answer()
    if not is_allowed(user.id):
        await query.edit_message_text("⛔️ AKSES DITOLAK\n\nAnda tidak memiliki akses.")
        return

    try:
        df = get_customer_data()
    except Exception as e:
        print("Gagal mengambil data customer:", e)
        await query.edit_message_text("❌ Gagal membaca data customer.")
        return

    if index not in df.index:
        await query.edit_message_text("❌ Data customer sudah tidak tersedia.")
        return

    row = df.loc[index]
    caption = build_customer_detail(row)
    cust_id = str(row.get("CUST ID", "")).strip()
    photo_url = str(row.get("Foto Rumah", "")).strip()

    try:
        await query.delete_message()
    except Exception as e:
        print("[HIST DETAIL] Gagal menghapus list lama:", e)

    loading = None
    try:
        loading = await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="🔄 Mengambil foto rumah..."
        )
    except Exception as e:
        print("[HIST DETAIL] Gagal mengirim loading:", e)

    if not photo_url:
        if loading:
            try: await loading.delete()
            except Exception: pass
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=f"{caption}\n\n📷 Foto Rumah tidak tersedia.",
            reply_markup=build_hist_back_keyboard(user.id)
        )
        return

    photo_result = get_customer_photo_from_url(photo_url)

    if loading:
        try: await loading.delete()
        except Exception: pass

    if not photo_result:
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=(
                f"{caption}\n\n"
                "📷 Foto Rumah tidak dapat diambil.\n\n"
                "Pastikan link Google Drive dapat diakses oleh siapa saja yang memiliki link."
            ),
            reply_markup=build_hist_back_keyboard(user.id)
        )
        return

    image_bytes, mime_type, extension = photo_result
    try:
        photo_file = io.BytesIO(image_bytes)
        photo_file.name = f"foto_rumah_{cust_id}.{extension}"
        photo_file.seek(0)
        await context.bot.send_photo(
            chat_id=query.message.chat_id,
            photo=photo_file,
            caption=caption,
            reply_markup=build_hist_back_keyboard(user.id)
        )
    except Exception as e:
        print("[HIST DETAIL] Gagal mengirim foto:", e)
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=f"{caption}\n\n❌ Foto gagal dikirim ke Telegram.\n\nError: {e}",
            reply_markup=build_hist_back_keyboard(user.id)
        )


# =========================================================
# HIST BACK
# =========================================================

async def hist_back_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return

    user = query.from_user
    try:
        parts = query.data.split(":")
        if len(parts) != 2:
            raise ValueError
        owner_id = int(parts[1])
    except (ValueError, TypeError):
        await query.answer("❌ Tombol tidak valid.", show_alert=True)
        return

    if int(user.id) != owner_id or context.user_data.get("hist_owner_id") != int(user.id):
        await query.answer("⛔️ Tombol ini bukan untuk Anda.", show_alert=True)
        return

    await query.answer()
    keyword = context.user_data.get("hist_keyword")
    if not keyword:
        await query.message.reply_text("❌ Pencarian sebelumnya sudah tidak tersedia.")
        return

    try:
        df = get_customer_data()
        hasil = build_hist_result(df, keyword)
    except Exception as e:
        print("[HIST BACK] Gagal membaca data:", e)
        await query.message.reply_text("❌ Gagal membaca data customer.")
        return

    if hasil.empty:
        await query.message.reply_text("❌ Data customer sudah tidak ditemukan.")
        return

    total_pages = max(1, (len(hasil) + HIST_PER_PAGE - 1) // HIST_PER_PAGE)
    page = int(context.user_data.get("hist_page", 0))
    page = max(0, min(page, total_pages - 1))
    context.user_data["hist_page"] = page
    context.user_data["hist_indexes"] = [int(i) for i in hasil.index]

    text, markup = build_hist_list_message(hasil, keyword, user.id, page)
    try: await query.message.delete()
    except Exception: pass
    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=text,
        reply_markup=markup
    )


# =========================================================
# HIST PAGINATION
# =========================================================

async def hist_page_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return

    user = query.from_user
    try:
        parts = query.data.split(":")
        if len(parts) != 3:
            raise ValueError
        owner_id = int(parts[1])
        page = int(parts[2])
    except (ValueError, TypeError):
        await query.answer("❌ Tombol tidak valid.", show_alert=True)
        return

    if int(user.id) != owner_id or context.user_data.get("hist_owner_id") != int(user.id):
        await query.answer("⛔️ Tombol ini bukan untuk Anda.", show_alert=True)
        return

    await query.answer()
    keyword = context.user_data.get("hist_keyword")
    if not keyword:
        await query.answer("❌ Session HIST sudah tidak tersedia.", show_alert=True)
        return

    try:
        hasil = build_hist_result(get_customer_data(), keyword)
    except Exception as e:
        print("[HIST PAGE] Gagal mengambil data:", e)
        await query.answer("❌ Gagal membaca data customer.", show_alert=True)
        return

    if hasil.empty:
        await query.answer("❌ Data customer sudah tidak ditemukan.", show_alert=True)
        return

    total_pages = max(1, (len(hasil) + HIST_PER_PAGE - 1) // HIST_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    context.user_data["hist_page"] = page
    context.user_data["hist_indexes"] = [int(i) for i in hasil.index]

    text, markup = build_hist_list_message(hasil, keyword, user.id, page)
    try:
        await query.edit_message_text(text=text, reply_markup=markup)
    except Exception as e:
        print("[HIST PAGE] Gagal edit halaman:", e)


# =========================================================
# KELOLA DATA
# =========================================================

def parse_aktivasi_message(raw_text):
    """Mengubah format pesan aktivasi menjadi kolom Sheet Customer."""
    aliases = {
        "TIM": "Tim", "TIM INSTALASI": "Tim", "TANGGAL": "Tanggal",
        "NAMA": "Nama", "BRIM ID": "BRIM ID", "CUST ID": "CUST ID",
        "SN": "SN", "LAYANAN": "Layanan", "ALAMAT": "Alamat",
        "PN": "PN", "PHONE NUMBER": "PN", "NO HP": "PN",
        "NO TELP": "PN", "NOMOR HP": "PN", "ODP": "ODP",
        "KODE DP": "ODP", "PORT DP": "Port DP", "P KABEL": "Kabel",
        "KABEL": "Kabel", "TIKOR CUST": "Tikor", "TIKOR": "Tikor",
        "FOTO RUMAH": "Foto Rumah", "LINK FOTO RUMAH": "Foto Rumah"
    }
    result = {column: "" for column in CUSTOMER_COLUMNS}
    for raw_line in str(raw_text).splitlines():
        line = raw_line.strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = normalize(key.replace("*", "").strip())
        value = value.strip()
        target = aliases.get(key)
        if target:
            result[target] = value
    # Tanggal dari format contoh: 12 November 2026 tetap disimpan apa adanya.
    return result


def customer_identity(row):
    for key in ("CUST ID", "BRIM ID", "SN"):
        value = str(row.get(key, "")).strip()
        if value:
            return key, value
    return None, None


def write_customer_to_sheet(action, row=None, identity_key=None, identity_value=None):
    """Kirim operasi tambah/edit/hapus ke Google Apps Script Web App."""
    if not CUSTOMER_WRITE_URL or not CUSTOMER_WRITE_SECRET:
        raise RuntimeError(
            "CUSTOMER_WRITE_URL/CUSTOMER_WRITE_SECRET belum diatur di Environment Variables."
        )
    payload = {
        "secret": CUSTOMER_WRITE_SECRET,
        "action": action,
        "row": row or {},
        "identity_key": identity_key or "CUST ID",
        "identity_value": str(identity_value or "").strip()
    }
    response = requests.post(CUSTOMER_WRITE_URL, json=payload, timeout=30)
    response.raise_for_status()
    try:
        result = response.json()
    except ValueError:
        raise RuntimeError("Respons Apps Script bukan JSON: " + response.text[:300])
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "Operasi Google Sheet gagal."))
    global cached_customer_df
    cached_customer_df = None
    return result


def customer_manage_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Add Customer", callback_data="customer_add")],
        [InlineKeyboardButton("✏️ Edit Customer", callback_data="customer_edit")],
        [InlineKeyboardButton("🗑 Delete Customer", callback_data="customer_delete")],
        [InlineKeyboardButton("⬅️ Kembali", callback_data="customer_manage_back")]
    ])


async def customer_manage_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    user = query.from_user
    await query.answer()
    if not is_owner(user.id):
        await query.edit_message_text("⛔️ Menu ini khusus owner.")
        return
    action = query.data
    if action == "customer_manage":
        await query.edit_message_text("👥 KELOLA DATA\n\nPilih tindakan:", reply_markup=customer_manage_keyboard())
    elif action == "customer_manage_back":
        await query.edit_message_text("Menu pengelolaan customer ditutup.")
    elif action == "customer_add":
        context.user_data["customer_mode"] = "add"
        await query.edit_message_text(
            "➕ TAMBAH CUSTOMER\n\n"
            "Kirim/paste pesan aktivasi lengkap.\n"
            "Kolom PN dan Foto Rumah boleh dikosongkan dahulu; keduanya dapat diisi lewat Edit Customer.\n\n"
            "Contoh label: TIM INSTALASI, TANGGAL, NAMA, BRIM ID, CUST ID, SN, "
            "LAYANAN, ALAMAT, TIKOR CUST, KODE DP, PORT DP, P KABEL, PN, FOTO RUMAH.\n\n"
            "Ketik /batal untuk membatalkan."
        )
    elif action in ("customer_edit", "customer_delete"):
        context.user_data["customer_mode"] = "edit_find" if action == "customer_edit" else "delete_find"
        await query.edit_message_text(
            ("✏️ EDIT CUSTOMER" if action == "customer_edit" else "🗑 DELETE CUSTOMER") +
            "Kirim CUST ID customer yang akan diproses.\n"
            "Ketik /batal untuk membatalkan."
        )


async def start_customer_command(update: Update, context: ContextTypes.DEFAULT_TYPE, mode: str):
    """Memulai alur kelola customer melalui command Telegram."""
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return
    if not is_owner(user.id):
        await message.reply_text("⛔️ Fitur kelola data hanya dapat digunakan oleh owner.")
        return

    context.user_data.pop("customer_pending", None)
    context.user_data["customer_mode"] = mode

    if mode == "add":
        await message.reply_text(
            "➕ TAMBAH CUSTOMER\n\n"
            "Kirim/paste pesan aktivasi lengkap.\n"
            "Kolom PN dan Foto Rumah boleh dikosongkan dahulu; keduanya dapat diisi lewat Edit Customer.\n\n"
            "Contoh label: TIM INSTALASI, TANGGAL, NAMA, BRIM ID, CUST ID, SN, "
            "LAYANAN, ALAMAT, TIKOR CUST, KODE DP, PORT DP, P KABEL, PN, FOTO RUMAH.\n\n"
            "Ketik /batal untuk membatalkan."
        )
    else:
        title = "✏️ EDIT CUSTOMER" if mode == "edit_find" else "🗑 HAPUS CUSTOMER"
        await message.reply_text(
            f"{title}\n\n"
            "Kirim CUST ID customer yang akan diproses.\n"
            "Ketik /batal untuk membatalkan."
        )


async def addcust(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_customer_command(update, context, "add")


async def editcust(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_customer_command(update, context, "edit_find")


async def delcust(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_customer_command(update, context, "delete_find")


async def customer_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message:
        return

    cancelled = False

    if context.user_data.pop("inputdatek_active", None):
        # Hapus album yang belum sempat diteruskan.
        pending = context.user_data.pop("inputdatek_pending_albums", {})
        for media_group_id in pending:
            job_name = f"datek_album_{update.effective_user.id}_{media_group_id}"
            for job in context.job_queue.get_jobs_by_name(job_name) if context.job_queue else []:
                job.schedule_removal()
        sent = int(context.user_data.pop("inputdatek_sent", 0))
        await message.reply_text(
            "❎ Sesi input DATEK dibatalkan.\n"
            f"Total foto yang sudah berhasil dikirim: {sent}"
        )
        cancelled = True

    if context.user_data.pop("odp_edit_pending", None):
        context.user_data.pop("odp_edit_session", None)
        await message.reply_text("❎ Proses edit port ODP dibatalkan.")
        cancelled = True

    if context.user_data.pop("customer_mode", None):
        context.user_data.pop("customer_pending", None)
        await message.reply_text("✅ Proses pengelolaan customer dibatalkan.")
        cancelled = True

    if not cancelled:
        await message.reply_text("ℹ️ Tidak ada proses yang sedang aktif.")


async def customer_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    if not user or not message or not message.text:
        return
    mode = context.user_data.get("customer_mode")
    if not mode:
        return
    if not is_owner(user.id):
        context.user_data.pop("customer_mode", None)
        await message.reply_text("⛔️ Fitur ini khusus owner.")
        return

    raw = message.text.strip()
    if raw.lower() == "/batal":
        await customer_cancel(update, context)
        return

    try:
        if mode == "add":
            row = parse_aktivasi_message(raw)
            if not row.get("CUST ID"):
                await message.reply_text("❌ CUST ID wajib ada. Silakan kirim ulang data aktivasi.")
                return
            if not row.get("Nama"):
                await message.reply_text("❌ NAMA wajib ada. Silakan kirim ulang data aktivasi.")
                return
            write_customer_to_sheet("add", row=row)
            context.user_data.pop("customer_mode", None)
            await message.reply_text(
                "✅ DATA CUSTOMER BERHASIL DITAMBAHKAN\n\n"
                f"Nama: {row['Nama']}\nCUST ID: {row['CUST ID']}\n"
                f"PN: {row.get('PN') or '(belum diisi)'}\n"
                f"Foto Rumah: {row.get('Foto Rumah') or '(belum diisi)'}"
            )
            return

        if mode in ("edit_find", "delete_find"):
            df = get_customer_data()
            if "CUST ID" not in df.columns:
                raise RuntimeError("Kolom CUST ID tidak ditemukan pada Sheet Customer.")
            match = df[df["CUST ID"].astype(str).str.strip() == raw]
            if match.empty:
                await message.reply_text("❌ CUST ID tidak ditemukan. Kirim CUST ID yang benar atau /batal.")
                return
            idx = int(match.index[0])
            old = {col: str(match.iloc[0].get(col, "") or "") for col in CUSTOMER_COLUMNS}
            context.user_data["customer_pending"] = {"index": idx, "row": old, "identity": raw}
            if mode == "delete_find":
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("✅ Ya, hapus", callback_data="customer_delete_confirm")],
                    [InlineKeyboardButton("❌ Batal", callback_data="customer_delete_cancel")]
                ])
                await message.reply_text(
                    f"⚠️ KONFIRMASI HAPUS CUSTOMER\n\nNama: {old.get('Nama', '-')}\n"
                    f"CUST ID: {raw}\nBRIM ID: {old.get('BRIM ID', '-')}\n\n"
                    "Data akan dihapus permanen dari Sheet Customer.", reply_markup=keyboard
                )
                context.user_data["customer_mode"] = "delete_confirm"
            else:
                context.user_data["customer_mode"] = "edit_data"
                await message.reply_text(
                    "✏️ DATA CUSTOMER DITEMUKAN\n\n"
                    f"Nama: {old.get('Nama', '-')}\nCUST ID: {raw}\n\n"
                    "Kirim ulang data dalam format aktivasi. Kolom yang tidak dicantumkan "
                    "(termasuk PN/Foto Rumah) akan mempertahankan nilai lama.\n"
                    "Ketik /batal untuk membatalkan."
                )
            return

        if mode == "edit_data":
            pending = context.user_data.get("customer_pending")
            if not pending:
                raise RuntimeError("Sesi edit tidak ditemukan. Mulai ulang dari menu customer.")
            updated = dict(pending["row"])
            parsed = parse_aktivasi_message(raw)
            # Hanya timpa kolom yang memang ada di pesan; kosongkan PN/Foto Rumah hanya jika labelnya dikirim eksplisit.
            labels = {
                "TIM", "TIM INSTALASI", "TANGGAL", "NAMA", "BRIM ID", "CUST ID", "SN", "LAYANAN", "ALAMAT",
                "PN", "PHONE NUMBER", "NO HP", "NO TELP", "NOMOR HP", "ODP", "KODE DP", "PORT DP", "P KABEL", "KABEL",
                "TIKOR CUST", "TIKOR", "FOTO RUMAH", "LINK FOTO RUMAH"
            }
            explicit = set()
            for line in raw.splitlines():
                if ":" in line:
                    k = normalize(line.split(":", 1)[0].replace("*", "").strip())
                    if k in labels:
                        explicit.add(k)
            alias_to_col = {
                "TIM":"Tim", "TIM INSTALASI":"Tim", "TANGGAL":"Tanggal", "NAMA":"Nama", "BRIM ID":"BRIM ID",
                "CUST ID":"CUST ID", "SN":"SN", "LAYANAN":"Layanan", "ALAMAT":"Alamat", "PN":"PN",
                "PHONE NUMBER":"PN", "NO HP":"PN", "NO TELP":"PN", "NOMOR HP":"PN", "ODP":"ODP", "KODE DP":"ODP",
                "PORT DP":"Port DP", "P KABEL":"Kabel", "KABEL":"Kabel", "TIKOR CUST":"Tikor", "TIKOR":"Tikor",
                "FOTO RUMAH":"Foto Rumah", "LINK FOTO RUMAH":"Foto Rumah"
            }
            for label in explicit:
                col = alias_to_col[label]
                updated[col] = parsed[col]
            if not updated.get("CUST ID"):
                raise RuntimeError("CUST ID tidak boleh kosong.")
            write_customer_to_sheet("edit", row=updated, identity_key="CUST ID", identity_value=pending["identity"])
            context.user_data.pop("customer_mode", None)
            context.user_data.pop("customer_pending", None)
            await message.reply_text("✅ DATA CUSTOMER BERHASIL DIPERBARUI.\n\nPerubahan sudah dikirim ke Google Sheet.")
            return
    except Exception as e:
        print("[CUSTOMER MANAGE]", repr(e))
        await message.reply_text(f"❌ Gagal memproses data customer:\n{e}")


async def customer_delete_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    await query.answer()
    if not is_owner(query.from_user.id):
        await query.edit_message_text("⛔️ Khusus owner.")
        return
    if query.data == "customer_delete_cancel":
        context.user_data.pop("customer_mode", None)
        context.user_data.pop("customer_pending", None)
        await query.edit_message_text("❎ Penghapusan dibatalkan.")
        return
    pending = context.user_data.get("customer_pending")
    if not pending:
        await query.edit_message_text("❌ Sesi hapus sudah tidak tersedia. Ulangi dari menu.")
        return
    try:
        write_customer_to_sheet("delete", identity_key="CUST ID", identity_value=pending["identity"])
        context.user_data.pop("customer_mode", None)
        context.user_data.pop("customer_pending", None)
        await query.edit_message_text("✅ DATA CUSTOMER BERHASIL DIHAPUS DARI GOOGLE SHEET.")
    except Exception as e:
        print("[CUSTOMER DELETE]", repr(e))
        await query.edit_message_text(f"❌ Gagal menghapus customer:\n{e}")




# =========================================================
# EDIT DATA PORT ODP (OWNER DAN USER LEVEL 2)
# =========================================================

ODP_EDIT_PORTS_PER_PAGE = 6


def get_odp_row_by_name(odp_name):
    """Ambil satu baris ODP berdasarkan Nama ODP dari data terbaru."""
    df = pd.read_csv(
        URL,
        dtype={column: str for column in ["PIN"] + ODP_PORT_COLUMNS}
    ).fillna("")
    if "Nama ODP" not in df.columns:
        raise RuntimeError("Kolom 'Nama ODP' tidak ditemukan pada Sheet ODP.")
    match = df[
        df["Nama ODP"].astype(str).str.strip().str.upper()
        == str(odp_name).strip().upper()
    ]
    if match.empty:
        return None
    if len(match) > 1:
        raise RuntimeError(f"Ditemukan lebih dari satu baris dengan Nama ODP {odp_name}.")
    return match.iloc[0].to_dict()


def write_odp_port(odp_name, port, value):
    """Kirim perubahan satu port ke Apps Script khusus Sheet ODP."""
    if not ODP_WRITE_URL or not ODP_WRITE_SECRET:
        raise RuntimeError(
            "ODP_WRITE_URL dan ODP_WRITE_SECRET belum diatur di Environment Variables Railway."
        )
    if port not in ODP_PORT_COLUMNS:
        raise ValueError("Nama port tidak valid.")
    payload = {
        "secret": ODP_WRITE_SECRET,
        "action": "edit_odp_port",
        "odp_name": str(odp_name).strip(),
        "port": port,
        "value": str(value).strip()
    }
    response = requests.post(ODP_WRITE_URL, json=payload, timeout=30)
    response.raise_for_status()
    try:
        result = response.json()
    except ValueError:
        raise RuntimeError("Respons Apps Script bukan JSON: " + response.text[:300])
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "Gagal memperbarui port ODP."))
    global cached_df
    cached_df = None
    return result


def build_odp_edit_port_keyboard(odp_name, row, owner_id, page=0):
    """Buat tombol port 6 per halaman; label menampilkan Cust ID jika terisi."""
    total_pages = (len(ODP_PORT_COLUMNS) + ODP_EDIT_PORTS_PER_PAGE - 1) // ODP_EDIT_PORTS_PER_PAGE
    page = max(0, min(page, total_pages - 1))
    start = page * ODP_EDIT_PORTS_PER_PAGE
    keyboard = []
    for port in ODP_PORT_COLUMNS[start:start + ODP_EDIT_PORTS_PER_PAGE]:
        current = str(row.get(port, "") or "").strip()
        if current and "/" in current:
            cust_id = current.split("/", 1)[0].strip()
        else:
            cust_id = current
        label = f"{port} - {cust_id}" if current else f"{port} - "
        keyboard.append([InlineKeyboardButton(
            label[:60],
            callback_data=f"odpedit_port:{owner_id}:{port}"
        )])
    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(
            "⬅️ Prev", callback_data=f"odpedit_page:{owner_id}:{page - 1}"
        ))
    if page < total_pages - 1:
        navigation.append(InlineKeyboardButton(
            "Next ➡️", callback_data=f"odpedit_page:{owner_id}:{page + 1}"
        ))
    if navigation:
        keyboard.append(navigation)
    keyboard.append([InlineKeyboardButton(
        "❌ Tutup", callback_data=f"odpedit_close:{owner_id}"
    )])
    return InlineKeyboardMarkup(keyboard)


def build_odp_edit_port_text(odp_name, row, page=0):
    total_pages = (len(ODP_PORT_COLUMNS) + ODP_EDIT_PORTS_PER_PAGE - 1) // ODP_EDIT_PORTS_PER_PAGE
    start = page * ODP_EDIT_PORTS_PER_PAGE + 1
    end = min(start + ODP_EDIT_PORTS_PER_PAGE - 1, len(ODP_PORT_COLUMNS))
    return (
        f"🛠 EDIT PORT ODP: {odp_name}\n\n"
        f"Halaman {page + 1}/{total_pages} | Port {start}-{end}\n"
        "Pilih port yang ingin ditambah/diubah.\n"
        "Port yang sudah terisi menampilkan Cust ID pada nama tombol."
    )


async def editodp(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return
    if not (is_owner(user.id) or is_level2(user.id)):
        await message.reply_text("⛔️ Perintah /editodp hanya dapat digunakan oleh owner dan user Level 2.")
        return
    if not context.args:
        await message.reply_text("Format: /editodp <Nama ODP>\nContoh: /editodp LTU110101")
        return
    odp_name = " ".join(context.args).strip()
    try:
        row = get_odp_row_by_name(odp_name)
    except Exception as e:
        await message.reply_text(f"❌ Gagal membaca data ODP:\n{e}")
        return
    if row is None:
        await message.reply_text(f"❌ ODP {odp_name} tidak ditemukan.")
        return
    context.user_data["odp_edit_session"] = {
        "odp_name": str(row.get("Nama ODP", odp_name)).strip(),
        "page": 0
    }
    await message.reply_text(
        build_odp_edit_port_text(odp_name, row, 0),
        reply_markup=build_odp_edit_port_keyboard(odp_name, row, user.id, 0)
    )


async def odp_edit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return
    user = query.from_user
    parts = query.data.split(":")
    action = parts[0]
    try:
        owner_id = int(parts[1])
    except (IndexError, ValueError):
        await query.answer("Tombol tidak valid.", show_alert=True)
        return
    if user.id != owner_id:
        await query.answer("⛔️ Tombol ini bukan untuk Anda.", show_alert=True)
        return
    if not (is_owner(user.id) or is_level2(user.id)):
        await query.answer("⛔️ Khusus owner dan user Level 2.", show_alert=True)
        return
    session = context.user_data.get("odp_edit_session") or {}
    odp_name = session.get("odp_name")
    if not odp_name:
        await query.answer("Sesi edit berakhir. Jalankan /editodp lagi.", show_alert=True)
        return

    if action == "odpedit_close":
        context.user_data.pop("odp_edit_session", None)
        context.user_data.pop("odp_edit_pending", None)
        await query.answer()
        await query.edit_message_text("❎ Menu edit port ditutup.")
        return

    if action == "odpedit_page":
        try:
            page = int(parts[2])
            row = get_odp_row_by_name(odp_name)
            if row is None:
                raise RuntimeError("ODP tidak ditemukan.")
            page = max(0, min(page, 2))
            session["page"] = page
            await query.answer()
            await query.edit_message_text(
                build_odp_edit_port_text(odp_name, row, page),
                reply_markup=build_odp_edit_port_keyboard(odp_name, row, user.id, page)
            )
        except Exception as e:
            await query.answer(f"Gagal memuat halaman: {e}", show_alert=True)
        return

    if action == "odpedit_port":
        port = parts[2] if len(parts) > 2 else ""
        if port not in ODP_PORT_COLUMNS:
            await query.answer("Port tidak valid.", show_alert=True)
            return
        try:
            row = get_odp_row_by_name(odp_name)
            if row is None:
                raise RuntimeError("ODP tidak ditemukan.")
            current = str(row.get(port, "") or "").strip()
            context.user_data["odp_edit_pending"] = {"odp_name": odp_name, "port": port}
            await query.answer()
            await query.message.reply_text(
                f"✏️ EDIT {port} — {odp_name}\n\n"
                f"Nilai saat ini: {current or '(kosong)'}\n\n"
                "Kirim nilai dengan format:\n"
                "`1002843060/4857544301698FB8`\n\n"
                "Format: CUST ID/SN ONT\n"
                "Kirim KOSONGKAN (tanpa garis miring) untuk menghapus isi port, atau /batal untuk membatalkan.",
                parse_mode="Markdown",
                reply_markup=ForceReply(selective=True)
            )
        except Exception as e:
            await query.answer(f"Gagal membuka port: {e}", show_alert=True)


async def odp_edit_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message
    if not user or not message or not message.text:
        return
    pending = context.user_data.get("odp_edit_pending")
    if not pending:
        return
    if not (is_owner(user.id) or is_level2(user.id)):
        context.user_data.pop("odp_edit_pending", None)
        return
    raw = message.text.strip()
    if raw.lower() in {"/batal", "/cancel"}:
        context.user_data.pop("odp_edit_pending", None)
        await message.reply_text("❎ Edit port dibatalkan.")
        return
    if raw.lower() == "kosongkan":
        value = ""
    else:
        if raw.count("/") != 1:
            await message.reply_text(
                "❌ Format tidak sesuai. Gunakan CUST ID/SN ONT.\n"
                "Contoh: 1002843060/4857544301698FB8\n"
                "Kirim ulang atau /batal."
            )
            return
        cust_id, sn = [part.strip() for part in raw.split("/", 1)]
        if not cust_id or not sn:
            await message.reply_text("❌ CUST ID dan SN ONT wajib terisi. Kirim ulang atau /batal.")
            return
        value = f"{cust_id}/{sn}"
    try:
        write_odp_port(pending["odp_name"], pending["port"], value)
        context.user_data.pop("odp_edit_pending", None)
        row = get_odp_row_by_name(pending["odp_name"]) or {}
        page = int((context.user_data.get("odp_edit_session") or {}).get("page", 0))
        await message.reply_text(
            f"✅ {pending['port']} pada {pending['odp_name']} berhasil "
            f"{'dikosongkan' if not value else 'diperbarui'}.\n"
            f"Nilai: {value or '(kosong)'}"
        )
        await message.reply_text(
            build_odp_edit_port_text(pending["odp_name"], row, page),
            reply_markup=build_odp_edit_port_keyboard(
                pending["odp_name"], row, user.id, page
            )
        )
    except Exception as e:
        print("[EDIT ODP]", repr(e))
        await message.reply_text(f"❌ Gagal memperbarui port:\n{e}")



# =========================================================
# INPUT DOKUMENTASI TEKNISI (DATEK)
# =========================================================

DATEK_TARGET_CHAT_ID = -1003736457164
DATEK_TARGET_THREAD_ID = 103


async def inputdatek(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Memulai sesi pengiriman album foto dokumentasi ke topic DATEK."""
    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if not (is_owner(user.id) or is_level2(user.id)):
        await message.reply_text("⛔️ Perintah /inputdatek hanya dapat digunakan oleh owner dan user Level 2.")
        return

    # Owner boleh memulai dari mana saja; user Level 2 wajib japri bot.
    if not is_owner(user.id) and chat.type != "private":
        await message.reply_text(
            "⛔️ User Level 2 hanya dapat menggunakan /inputdatek melalui chat pribadi (japri) bot."
        )
        return

    context.user_data["inputdatek_active"] = True
    context.user_data["inputdatek_sent"] = 0
    context.user_data["inputdatek_pending_albums"] = {}

    await message.reply_text(
        "📷 INPUT DOKUMENTASI DATEK AKTIF\n\n"
        "Silakan kirim beberapa foto sekaligus sebagai satu album (maksimal 10 foto per album). "
        "Caption/keterangan akan ikut dikirim bersama album.\n\n"
        "Bot akan meneruskan album utuh ke topic DATEK setelah semua foto diterima.\n"
        "Ketik /selesai jika sudah selesai, atau /batal untuk membatalkan sesi."
    )


async def flush_datek_album(context: ContextTypes.DEFAULT_TYPE, user_id: int, media_group_id: str):
    """Mengirim satu album yang sudah terkumpul ke topic DATEK."""
    user_data = context.application.user_data.get(user_id, {})
    pending = user_data.get("inputdatek_pending_albums", {})
    album = pending.pop(str(media_group_id), None)
    if not album:
        return 0

    media = []
    for item in album:
        media.append(InputMediaPhoto(
            media=item["file_id"],
            caption=item.get("caption"),
            caption_entities=item.get("caption_entities")
        ))

    try:
        if len(media) == 1:
            item = album[0]
            await context.bot.send_photo(
                chat_id=DATEK_TARGET_CHAT_ID,
                photo=item["file_id"],
                caption=item.get("caption"),
                caption_entities=item.get("caption_entities"),
                message_thread_id=DATEK_TARGET_THREAD_ID
            )
        else:
            await context.bot.send_media_group(
                chat_id=DATEK_TARGET_CHAT_ID,
                media=media,
                message_thread_id=DATEK_TARGET_THREAD_ID
            )

        count = len(album)
        user_data["inputdatek_sent"] = int(user_data.get("inputdatek_sent", 0)) + count
        origin_chat_id = album[0].get("origin_chat_id")
        if origin_chat_id:
            await context.bot.send_message(
                chat_id=origin_chat_id,
                text=f"✅ Album DATEK berhasil dikirim utuh ke topic.\nJumlah foto dalam album: {count}"
            )
        return count
    except Exception as e:
        print(f"[INPUTDATEK] Gagal mengirim album user={user_id}: {e}")
        origin_chat_id = album[0].get("origin_chat_id")
        if origin_chat_id:
            await context.bot.send_message(
                chat_id=origin_chat_id,
                text="❌ Album DATEK gagal dikirim. Pastikan bot menjadi anggota grup dan memiliki izin mengirim media pada topic tujuan."
            )
        return 0


async def inputdatek_album_job(context: ContextTypes.DEFAULT_TYPE):
    data = context.job.data
    await flush_datek_album(context, data["user_id"], data["media_group_id"])


async def inputdatek_photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mengumpulkan foto berdasarkan media_group_id lalu meneruskannya sebagai satu album."""
    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message or not message.photo:
        return

    if not context.user_data.get("inputdatek_active"):
        return

    if not is_owner(user.id) and chat.type != "private":
        await message.reply_text(
            "⛔️ Pengiriman DATEK untuk user Level 2 hanya diperbolehkan melalui japri bot."
        )
        return

    if not context.job_queue:
        await message.reply_text("❌ Fitur pengiriman album membutuhkan JobQueue. Pastikan paket python-telegram-bot[job-queue] terpasang di Railway.")
        return

    # Telegram mengirim setiap item album sebagai update terpisah dengan media_group_id sama.
    media_group_id = str(message.media_group_id or f"single_{message.message_id}")
    pending = context.user_data.setdefault("inputdatek_pending_albums", {})
    album = pending.setdefault(media_group_id, [])
    album.append({
        "file_id": message.photo[-1].file_id,
        "caption": message.caption,
        "caption_entities": message.caption_entities,
        "origin_chat_id": chat.id
    })

    # Reset timer setiap foto masuk agar album dikirim setelah seluruh item diterima.
    job_name = f"datek_album_{user.id}_{media_group_id}"
    for job in context.job_queue.get_jobs_by_name(job_name):
        job.schedule_removal()
    context.job_queue.run_once(
        inputdatek_album_job,
        when=2.0,
        data={"user_id": user.id, "media_group_id": media_group_id},
        name=job_name
    )


async def inputdatek_finish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Mengirim sisa album yang tertunda lalu mengakhiri sesi input DATEK."""
    message = update.effective_message
    user = update.effective_user
    if not message or not user:
        return

    if not context.user_data.get("inputdatek_active"):
        await message.reply_text("ℹ️ Tidak ada sesi /inputdatek yang sedang aktif.")
        return

    # Paksa kirim album yang masih menunggu timer.
    pending = context.user_data.get("inputdatek_pending_albums", {})
    for media_group_id in list(pending.keys()):
        job_name = f"datek_album_{user.id}_{media_group_id}"
        for job in context.job_queue.get_jobs_by_name(job_name) if context.job_queue else []:
            job.schedule_removal()
        await flush_datek_album(context, user.id, media_group_id)

    sent = int(context.user_data.get("inputdatek_sent", 0))
    context.user_data.pop("inputdatek_active", None)
    context.user_data.pop("inputdatek_sent", None)
    context.user_data.pop("inputdatek_pending_albums", None)

    await message.reply_text(
        "✅ SESI INPUT DATEK SELESAI\n\n"
        f"Total foto berhasil dikirim: {sent}"
    )


# =========================================================
# CHECK OLT - CMC TOOLS
# =========================================================

def _cmc_get_xsrf_token(session):
    """Ambil token CSRF dari cookie Laravel/XSRF bila tersedia."""
    token = session.cookies.get("XSRF-TOKEN")
    if token:
        return unquote(token)
    return None


def check_olt_api(olt_port):
    """Login ke CMC Tools lalu mengambil data ONT pada port OLT."""
    if (not CMC_USERNAME or not CMC_PASSWORD
            or CMC_USERNAME == "ISI_USERNAME_CMC_TOOLS"
            or CMC_PASSWORD == "ISI_PASSWORD_CMC_TOOLS"):
        raise ValueError(
            "Username/password CMC Tools belum diisi pada konfigurasi bot."
        )

    session = requests.Session()
    session.headers.update({
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": CMC_BASE_URL,
        "Referer": f"{CMC_BASE_URL}/",
        "User-Agent": "Mozilla/5.0",
    })

    # Bootstrap cookie sesi dan XSRF token.
    bootstrap = session.get(CMC_LOGIN_URL, timeout=CMC_TIMEOUT)
    bootstrap.raise_for_status()

    xsrf = _cmc_get_xsrf_token(session)
    if xsrf:
        session.headers["X-XSRF-TOKEN"] = xsrf

    # Login. CMC Tools pada sesi browser menggunakan endpoint /login.
    login = session.post(
        CMC_LOGIN_URL,
        json={"username": CMC_USERNAME, "password": CMC_PASSWORD},
        timeout=CMC_TIMEOUT,
        allow_redirects=True,
    )
    login.raise_for_status()

    # Refresh XSRF token setelah login karena server dapat menerbitkan
    # cookie baru untuk sesi yang sudah terautentikasi.
    xsrf = _cmc_get_xsrf_token(session)
    if xsrf:
        session.headers["X-XSRF-TOKEN"] = xsrf

    response = session.post(
        CMC_OLT_URL,
        json={"id_olt": CMC_OLT_ID, "olt_port": olt_port},
        timeout=CMC_TIMEOUT,
    )
    response.raise_for_status()

    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError(
            "Respons CMC Tools bukan JSON. Periksa kembali proses login/API."
        ) from exc

    if not isinstance(result, dict):
        raise RuntimeError("Format respons CMC Tools tidak sesuai.")

    # Beberapa kondisi autentikasi bisa tetap menghasilkan HTTP 200.
    message = str(result.get("message", "")).lower()
    if result.get("code") not in (200, "200", None):
        raise RuntimeError(
            f"CMC Tools menolak permintaan: {result.get('message', result.get('code'))}"
        )
    if any(word in message for word in ("unauthorized", "unauthenticated", "login", "token mismatch")):
        raise RuntimeError(
            "Autentikasi CMC Tools gagal. Periksa username/password atau format login."
        )

    return result


def _format_olt_value(value):
    if value is None or str(value).strip() == "":
        return "-"
    return str(value).strip()


@access_required
async def checkolt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text(
            "Format: /checkolt <port>\n"
            "Contoh: /checkolt 0/1/3"
        )
        return

    olt_port = context.args[0].strip()
    if not re.fullmatch(r"\d+/\d+/\d+", olt_port):
        await update.message.reply_text(
            "Format port tidak valid.\n"
            "Gunakan format: /checkolt 0/1/3"
        )
        return

    status_message = await update.message.reply_text(
        f"⏳ Mengambil data ONT OLT {CMC_OLT_ID}, port {olt_port}..."
    )

    try:
        result = await asyncio.to_thread(check_olt_api, olt_port)
        data = result.get("data") or []
        if not isinstance(data, list):
            raise RuntimeError("Data ONT dari API tidak berbentuk daftar.")

        total_data = result.get("total_data", len(data))
        total_online_api = result.get("total_online")
        lines = [
            "📡 HASIL CHECK OLT",
            f"OLT ID     : {CMC_OLT_ID}",
            f"OLT Port   : {olt_port}",
            f"Total data : {_format_olt_value(total_data)}",
        ]
        if total_online_api is not None:
            lines.append(f"Total online (API): {_format_olt_value(total_online_api)}")
        lines.append("")

        if not data:
            lines.append("Tidak ada data ONT pada port ini.")
        else:
            for index, ont in enumerate(data, start=1):
                if not isinstance(ont, dict):
                    continue
                state = _format_olt_value(ont.get("run_state"))
                lines.extend([
                    f"━━━ ONT {index} ━━━",
                    f"Status       : {state}",
                    f"ONT ID       : {_format_olt_value(ont.get('ont_id'))}",
                    f"Serial Number: {_format_olt_value(ont.get('serial_number'))}",
                    f"Type         : {_format_olt_value(ont.get('type'))}",
                    f"Description  : {_format_olt_value(ont.get('description'))}",
                    f"Distance     : {_format_olt_value(ont.get('distance'))}",
                    f"RX Power     : {_format_olt_value(ont.get('rx_power'))}",
                    f"TX Power     : {_format_olt_value(ont.get('tx_power'))}",
                    f"Last Uptime  : {_format_olt_value(ont.get('last_uptime'))}",
                    f"Last Downtime: {_format_olt_value(ont.get('last_downtime'))}",
                    f"Down Cause   : {_format_olt_value(ont.get('last_downcause'))}",
                    "",
                ])

        # Telegram membatasi panjang pesan; pecah tanpa memotong detail ONT.
        chunks = []
        current = ""
        for line in lines:
            candidate = (current + "\n" + line).strip() if current else line
            if len(candidate) > 3800 and current:
                chunks.append(current)
                current = line
            else:
                current = candidate
        if current:
            chunks.append(current)

        await status_message.edit_text(chunks[0])
        for chunk in chunks[1:]:
            await update.message.reply_text(chunk)

    except requests.exceptions.Timeout:
        await status_message.edit_text(
            "❌ Koneksi ke CMC Tools timeout. Silakan coba kembali."
        )
    except requests.exceptions.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "-"
        await status_message.edit_text(
            f"❌ HTTP error dari CMC Tools (status {status}). "
            "Periksa sesi login dan akses akun CMC Tools."
        )
    except requests.exceptions.RequestException as exc:
        print(f"[CHECKOLT REQUEST ERROR] {exc}")
        await status_message.edit_text(
            "❌ Tidak dapat terhubung ke CMC Tools. Periksa koneksi server bot."
        )
    except Exception as exc:
        print(f"[CHECKOLT ERROR] {type(exc).__name__}: {exc}")
        await status_message.edit_text(f"❌ Gagal check OLT: {exc}")


# =========================================================
# MENU
# =========================================================

@access_required
async def menu(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    keyboard = [

        [
            InlineKeyboardButton(
                "📍 Cari RK",
                callback_data="cari"
            )
        ],

        [
            InlineKeyboardButton(
                "📍 Detail PIU",
                callback_data="piu"
            )
        ],

        [
            InlineKeyboardButton(
                "ℹ️ Info ODP",
                callback_data="info"
            )
        ],

        [
            InlineKeyboardButton(
                "📋 History Cust",
                callback_data="hist"
            )
        ]

    ]

    if is_owner(update.effective_user.id):
        keyboard.append([
            InlineKeyboardButton("👥 Kelola Data", callback_data="customer_manage")
        ])


    await update.message.reply_text(
        "Pilih menu:",
        reply_markup=InlineKeyboardMarkup(
            keyboard
        )
    )


# =========================================================
# BUTTON HANDLER
# =========================================================

async def button_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    if not query:
        return


    user = query.from_user

    await query.answer()


    if not is_allowed(
        user.id
    ):

        try:

            await query.edit_message_text(
                "⛔️ AKSES DITOLAK\n\n"
                "Anda belum terdaftar sebagai pengguna bot.\n\n"
                "Silakan hubungi owner untuk mendapatkan akses."
            )

        except Exception:

            pass

        return


    if query.data == "cari":

        if not is_level2(
            user.id
        ):

            await query.edit_message_text(
                "⛔️ AKSES DITOLAK\n\n"
                "Menu /cari hanya dapat digunakan "
                "oleh user Level 2."
            )

            return


        await query.edit_message_text(
            "📍 CARI RK\n\n"
            "Gunakan:\n"
            "/cari <RK>\n\n"
            "Contoh:\n"
            "/cari GPK0"
        )

        return


    if query.data == "piu":

        await query.edit_message_text(
            "📍 DETAIL PIU\n\n"
            "Gunakan:\n"
            "/piu <PIU>\n\n"
            "Contoh:\n"
            "/piu 0/1/10"
        )

        return


    if query.data == "info":

        await query.edit_message_text(
            "Gunakan:\n"
            "/info <Nama ODP>\n\n"
            "Contoh:\n"
            "/info GPK010101"
        )

        return


    if query.data == "hist":

        await query.edit_message_text(
            "🔎 HISTORY CUSTOMER\n\n"
            "Gunakan:\n"
            "/hist <Nama/SN/Cust ID/BRIM ID/PN>\n\n"
            "PN bisa dicari dengan seluruh/sebagian nomor; spasi, +, dan tanda hubung diabaikan. +62 dan 62 setara.\n\n"
            "Contoh:\n"
            "/hist budi\n"
            "/hist +628123456789\n"
            "/hist 8123456"
        )

        return

    if query.data == "customer_manage":
        if not is_owner(user.id):
            await query.edit_message_text("⛔️ Menu ini khusus owner.")
            return
        await query.edit_message_text("👥 KELOLA DATA CUSTOMER\n\nPilih tindakan:", reply_markup=customer_manage_keyboard())
        return


# =========================================================
# ADD USER
# =========================================================

async def adduser(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if not user:
        return


    if not is_owner(
        user.id
    ):

        await update.message.reply_text(
            "⛔️ AKSES DITOLAK\n\n"
            "Hanya owner yang dapat menambahkan user."
        )

        return


    if not context.args:

        await update.message.reply_text(
            "Format:\n\n"
            "/adduser <Telegram ID> [level]\n\n"
            "Default level: 1\n\n"
            "Contoh user biasa:\n"
            "/adduser 392836663\n\n"
            "Contoh user Level 2:\n"
            "/adduser 392836663 2"
        )

        return


    try:

        new_user_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Telegram ID harus berupa angka."
        )

        return


    level = 1


    if len(
        context.args
    ) >= 2:

        try:

            level = int(
                context.args[1]
            )

        except ValueError:

            await update.message.reply_text(
                "❌ Level harus berupa angka 1 atau 2."
            )

            return


    if level not in (
        1,
        2
    ):

        await update.message.reply_text(
            "❌ Level hanya boleh 1 atau 2."
        )

        return


    if new_user_id == int(
        OWNER_ID
    ):

        await update.message.reply_text(
            "ℹ️ User tersebut adalah OWNER dan otomatis Level 2."
        )

        return


    allowed_users = load_users()


    user_key = str(
        new_user_id
    )


    old_level = allowed_users.get(
        user_key
    )


    allowed_users[
        user_key
    ] = level


    save_users(
        allowed_users
    )


    if old_level is None:

        message = (
            f"✅ USER BERHASIL DITAMBAHKAN\n\n"
            f"Telegram ID: `{new_user_id}`\n"
            f"Level: `{level}`"
        )

    else:

        message = (
            f"✅ LEVEL USER DIPERBARUI\n\n"
            f"Telegram ID: `{new_user_id}`\n"
            f"Level lama: `{old_level}`\n"
            f"Level baru: `{level}`"
        )


    await update.message.reply_text(
        message,
        parse_mode="Markdown"
    )


# =========================================================
# DELETE USER
# =========================================================

async def deluser(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if not user:
        return


    if not is_owner(
        user.id
    ):

        await update.message.reply_text(
            "⛔️ AKSES DITOLAK\n\n"
            "Hanya owner yang dapat menghapus user."
        )

        return


    if not context.args:

        await update.message.reply_text(
            "Format:\n\n"
            "/deluser <Telegram ID>\n\n"
            "Contoh:\n"
            "/deluser 392836663"
        )

        return


    try:

        delete_user_id = int(
            context.args[0]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Telegram ID harus berupa angka."
        )

        return


    if delete_user_id == int(
        OWNER_ID
    ):

        await update.message.reply_text(
            "❌ Owner tidak dapat dihapus."
        )

        return


    allowed_users = load_users()


    user_key = str(
        delete_user_id
    )


    if user_key not in allowed_users:

        await update.message.reply_text(
            f"ℹ️ User {delete_user_id} tidak ditemukan."
        )

        return


    allowed_users.pop(
        user_key
    )


    save_users(
        allowed_users
    )


    await update.message.reply_text(
        f"✅ AKSES USER DICABUT\n\n"
        f"Telegram ID: `{delete_user_id}`",
        parse_mode="Markdown"
    )


# =========================================================
# USERS
# =========================================================

async def users(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if not user:
        return


    if not is_owner(
        user.id
    ):

        await update.message.reply_text(
            "⛔️ AKSES DITOLAK\n\n"
            "Hanya owner yang dapat melihat daftar user."
        )

        return


    allowed_users = load_users()


    text = (
        "👥 USER YANG MEMILIKI AKSES\n\n"
    )


    for user_id in sorted(
        allowed_users,
        key=lambda x: int(x)
    ):

        level = allowed_users[
            user_id
        ]


        if int(
            user_id
        ) == int(
            OWNER_ID
        ):

            text += (
                f"👑 `{user_id}` — OWNER — Level 2\n"
            )

        elif level == 2:

            text += (
                f"⭐ `{user_id}` — Level 2\n"
            )

        else:

            text += (
                f"👤 `{user_id}` — Level 1\n"
            )


    text += (
        f"\nTotal user: "
        f"{len(allowed_users)}"
    )


    await update.message.reply_text(
        text,
        parse_mode="Markdown"
    )


# =========================================================
# SET LEVEL
# =========================================================

async def setlevel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if not user:
        return


    if not is_owner(
        user.id
    ):

        await update.message.reply_text(
            "⛔️ AKSES DITOLAK\n\n"
            "Hanya owner yang dapat mengubah level user."
        )

        return


    if len(
        context.args
    ) < 2:

        await update.message.reply_text(
            "Format:\n\n"
            "/setlevel <Telegram ID> <level>\n\n"
            "Contoh:\n"
            "/setlevel 392836663 2"
        )

        return


    try:

        target_user_id = int(
            context.args[0]
        )

        new_level = int(
            context.args[1]
        )

    except ValueError:

        await update.message.reply_text(
            "❌ Telegram ID dan level harus berupa angka."
        )

        return


    if new_level not in (
        1,
        2
    ):

        await update.message.reply_text(
            "❌ Level hanya boleh 1 atau 2."
        )

        return


    if target_user_id == int(
        OWNER_ID
    ):

        await update.message.reply_text(
            "ℹ️ Owner selalu Level 2."
        )

        return


    allowed_users = load_users()


    target_key = str(
        target_user_id
    )


    old_level = allowed_users.get(
        target_key
    )


    if old_level is None:

        await update.message.reply_text(
            "❌ User tidak ditemukan.\n\n"
            "Tambahkan terlebih dahulu dengan:\n"
            "/adduser <Telegram ID> <level>"
        )

        return


    allowed_users[
        target_key
    ] = new_level


    save_users(
        allowed_users
    )


    await update.message.reply_text(
        f"✅ LEVEL BERHASIL DIUBAH\n\n"
        f"Telegram ID: `{target_user_id}`\n"
        f"Level lama: `{old_level}`\n"
        f"Level baru: `{new_level}`",
        parse_mode="Markdown"
    )



# =========================================================
# ALERT OTOMATIS ODP DAN CUSTOMER
# =========================================================

def is_filled(value):
    """True jika nilai kolom tidak kosong/placeholder."""
    if value is None:
        return False
    value = str(value).strip()
    return value.lower() not in ("", "nan", "none", "null", "-", "--", "n/a")


def get_odp_name(row):
    return str(row.get("Nama ODP", "")).strip()


def get_odp_alert_status(row):
    """
    Mengembalikan status berdasarkan jumlah port terisi:
    0-8 = normal, 9-15 = hampir full, 16 = full.
    """
    total = count_customer(row)
    if total >= 16:
        status = "FULL"
    elif total >= 9:
        status = "HAMPIR_FULL"
    else:
        status = "NORMAL"
    return total, status


def customer_row_is_complete(row):
    """Baris customer dianggap lengkap jika semua kolom wajib terisi."""
    for column in CUSTOMER_REQUIRED_COLUMNS:
        if column not in row.index or not is_filled(row.get(column, "")):
            return False
    return True


def customer_alert_key(row):
    """
    Identitas stabil customer agar perubahan format/urutan baris
    tidak membuat alert yang sama dikirim berulang kali.
    """
    for column in ("CUST ID", "BRIM ID", "SN"):
        value = str(row.get(column, "")).strip()
        if is_filled(value):
            return f"{column}:{value.upper()}"
    # Fallback jika ID utama belum tersedia.
    values = [
        str(row.get(column, "")).strip().upper()
        for column in ("Nama", "Tanggal", "ODP", "Port DP", "Alamat")
    ]
    return "FALLBACK:" + "|".join(values)


def load_alert_state():
    """Membaca status alert yang tersimpan agar tidak spam saat restart."""
    default_state = {
        "odp_status": {},
        "odp_full_alert_date": {},
        "odp_almost_full_alert_count": {},
        "completed_customers": [],
        "initialized": False
    }
    try:
        if not os.path.exists(ALERT_STATE_FILE):
            return default_state
        with open(ALERT_STATE_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if not isinstance(saved, dict):
            return default_state
        saved.setdefault("odp_status", {})
        saved.setdefault("odp_full_alert_date", {})
        saved.setdefault("odp_almost_full_alert_count", {})
        saved.setdefault("completed_customers", [])
        saved.setdefault("initialized", False)
        return saved
    except Exception as e:
        print("[ALERT] Gagal membaca state alert:", e)
        return default_state


def save_alert_state(state):
    """Simpan state secara atomik untuk mengurangi risiko file korup."""
    temp_file = ALERT_STATE_FILE + ".tmp"
    try:
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(temp_file, ALERT_STATE_FILE)
    except Exception as e:
        print("[ALERT] Gagal menyimpan state alert:", e)


async def send_alert_to_groups(context, message):
    """Kirim alert ke semua grup yang dikonfigurasi."""
    for group_id in ALLOWED_GROUP_IDS:
        try:
            await context.bot.send_message(
                chat_id=group_id,
                text=message
            )
        except Exception as e:
            print(f"[ALERT] Gagal kirim ke grup {group_id}: {e}")


async def auto_alert_job(context: ContextTypes.DEFAULT_TYPE):
    """
    Mengecek sheet secara berkala.
    - ODP hampir FULL: 9-15 port terisi.
    - ODP FULL: 16 port terisi.
    - Customer baru: alert hanya setelah seluruh kolom wajib terisi.
    Status disimpan agar alert tidak dikirim ulang setiap interval.
    Alert ODP FULL dibatasi maksimal satu kali per ODP per hari (WITA).
    """
    state = load_alert_state()
    today_wita = datetime.now(ZoneInfo("Asia/Makassar")).date().isoformat()

    try:
        # Ambil data terbaru, bukan hanya mengandalkan cache.
        odp_df = pd.read_csv(
            URL,
            dtype={column: str for column in ["PIN"] + ODP_PORT_COLUMNS}
        ).fillna("")
        customer_df = pd.read_csv(CUSTOMER_URL, dtype=str).fillna("")
    except Exception as e:
        print("[ALERT] Gagal mengambil data Google Sheet:", e)
        return

    # Validasi kolom ODP agar kesalahan nama kolom terlihat di log.
    if "Nama ODP" not in odp_df.columns:
        print("[ALERT] Kolom 'Nama ODP' tidak ditemukan di Sheet ODP.")
        return

    missing_ports = [column for column in ODP_PORT_COLUMNS if column not in odp_df.columns]
    if missing_ports:
        print("[ALERT] Kolom port tidak ditemukan:", ", ".join(missing_ports))
        return

    current_odp_status = {}
    current_odp_counts = {}
    current_odp_names = {}
    odp_alerts = []

    # Gabungkan berdasarkan nama ODP terlebih dahulu supaya perubahan pada
    # ODP lain atau baris duplikat tidak memicu alert berulang untuk ODP ini.
    for _, row in odp_df.iterrows():
        odp_name = get_odp_name(row)
        if not is_filled(odp_name):
            continue

        total_ports, status = get_odp_alert_status(row)
        key = odp_name.strip().upper()

        # Jika nama ODP duplikat, pakai jumlah port terbesar yang terbaca.
        # Ini menghindari status tertimpa oleh baris duplikat yang lebih rendah.
        if key not in current_odp_counts or total_ports > current_odp_counts[key]:
            current_odp_counts[key] = total_ports
            current_odp_status[key] = status
            current_odp_names[key] = odp_name

    almost_full_alert_count = state.setdefault("odp_almost_full_alert_count", {})

    for key, total_ports in current_odp_counts.items():
        status = current_odp_status[key]
        odp_name = current_odp_names.get(key, key)
        previous_status = state["odp_status"].get(key)

        # Pemeriksaan pertama hanya membuat baseline, tidak mengirim alert
        # untuk kondisi yang sudah ada sebelum bot mulai memantau.
        if not state.get("initialized", False):
            almost_full_alert_count.setdefault(key, total_ports)
            if status == "FULL":
                state["odp_full_alert_date"][key] = today_wita
            continue

        # Migrasi state lama: jika sebelumnya sudah HAMPIR_FULL, anggap jumlah
        # saat ini sebagai baseline agar deploy tidak mengirim alert duplikat.
        if key not in almost_full_alert_count:
            if previous_status == "HAMPIR_FULL":
                # Pada kode lama alert HAMPIR_FULL dikirim saat pertama
                # masuk rentang, umumnya 9/16. Lanjutkan dari angka 9.
                almost_full_alert_count[key] = 9
            elif previous_status == "FULL":
                almost_full_alert_count[key] = 15
            else:
                almost_full_alert_count[key] = min(total_ports, 8)

        last_almost_full_alert_count = int(almost_full_alert_count.get(key, 0) or 0)

        if status == "FULL":
            # Maksimal satu alert FULL per nama ODP setiap hari (zona waktu WITA).
            last_full_alert_date = state["odp_full_alert_date"].get(key)
            if last_full_alert_date != today_wita:
                odp_alerts.append(
                    "🚨 ALERT ODP FULL\n\n"
                    f"ODP: {odp_name}\n"
                    f"Port terisi: {total_ports}/16\n"
                    "Status: FULL — seluruh port telah terisi."
                )
                state["odp_full_alert_date"][key] = today_wita
        elif 9 <= total_ports <= 15 and total_ports > last_almost_full_alert_count:
            # Kirim hanya saat jumlah port ODP ini naik ke level baru:
            # 9/16, lalu 10/16, 11/16, dan seterusnya. Perubahan ODP lain
            # tidak mengirim ulang alert selama jumlah ODP ini tidak bertambah.
            odp_alerts.append(
                "⚠️ ALERT ODP HAMPIR FULL\n\n"
                f"ODP: {odp_name}\n"
                f"Port terisi: {total_ports}/16\n"
                "Status: HAMPIR FULL."
            )
            almost_full_alert_count[key] = total_ports

    # Simpan status dan jumlah port terbaru untuk pemeriksaan berikutnya.
    state["odp_status"] = current_odp_status

    # Validasi kolom customer.
    missing_customer_columns = [
        column for column in CUSTOMER_REQUIRED_COLUMNS
        if column not in customer_df.columns
    ]
    if missing_customer_columns:
        print(
            "[ALERT] Kolom customer wajib tidak ditemukan di Sheet Customer:",
            ", ".join(missing_customer_columns)
        )
        # Tetap simpan status ODP yang berhasil diperiksa.
        if not state.get("initialized", False):
            state["initialized"] = True
        save_alert_state(state)
        for alert in odp_alerts:
            await send_alert_to_groups(context, alert)
        return

    known_customers = set(state.get("completed_customers", []))
    current_completed_customers = set()
    customer_alerts = []

    for _, row in customer_df.iterrows():
        if not customer_row_is_complete(row):
            continue

        key = customer_alert_key(row)
        current_completed_customers.add(key)

        if state.get("initialized", False) and key not in known_customers:
            odp_name = str(row.get("ODP", "")).strip()
            customer_name = str(row.get("Nama", "")).strip()
            customer_id = str(row.get("CUST ID", "")).strip()
            customer_alerts.append(
                "🆕 Pelanggan Baru Telah Terdaftar Pada "
                f"ODP: {odp_name}\n"
            )

    # Pertahankan daftar customer yang pernah lengkap, termasuk jika baris
    # kemudian dihapus dari sheet, supaya tidak alert ulang saat dimasukkan lagi.
    state["completed_customers"] = sorted(known_customers | current_completed_customers)

    # Kirim alert setelah semua perbandingan selesai.
    for alert in odp_alerts:
        await send_alert_to_groups(context, alert)

    for alert in customer_alerts:
        await send_alert_to_groups(context, alert)

    if not state.get("initialized", False):
        print(
            "[ALERT] Baseline awal disimpan. Alert hanya dikirim untuk "
            "perubahan baru setelah pemeriksaan pertama."
        )
        state["initialized"] = True

    save_alert_state(state)


# =========================================================
# MAIN
# =========================================================

def main():

    print(
        "================================="
    )

    print(
        "BOT ODP BIZNET"
    )

    print(
        f"OWNER_ID: {OWNER_ID}"
    )

    print(
        f"USERS_FILE: {USERS_FILE}"
    )

    print(
        f"USERS: {load_users()}"
    )

    print(
        "================================="
    )


    app = (
        Application
        .builder()
        .token(TOKEN)
        .build()
    )


    # =====================================================
    # GLOBAL CHAT ACCESS GUARD
    # =====================================================
    # Dipasang pada group=-1 agar pemeriksaan lokasi chat
    # dilakukan sebelum seluruh command/callback handler.

    app.add_handler(
        TypeHandler(
            Update,
            chat_access_guard
        ),
        group=-1
    )


    # =====================================================
    # COMMAND HANDLERS
    # =====================================================

    app.add_handler(
        CommandHandler(
            "start",
            start
        )
    )


    app.add_handler(
        CommandHandler(
            "info",
            info
        )
    )


    app.add_handler(
        CommandHandler(
            "cari",
            cari
        )
    )


    app.add_handler(
        CommandHandler(
            "piu",
            piu
        )
    )


    app.add_handler(
        CommandHandler(
            "hist",
            hist
        )
    )

    app.add_handler(
        CommandHandler(
            "checkolt",
            checkolt
        )
    )

    app.add_handler(CommandHandler("addcust", addcust))
    app.add_handler(CommandHandler("editcust", editcust))
    app.add_handler(CommandHandler("delcust", delcust))
    app.add_handler(CommandHandler("editodp", editodp))
    app.add_handler(CommandHandler("inputdatek", inputdatek))
    app.add_handler(CommandHandler("selesai", inputdatek_finish))


    app.add_handler(
        CommandHandler(
            "menu",
            menu
        )
    )


    app.add_handler(
        CommandHandler(
            "myid",
            myid
        )
    )


    app.add_handler(
        CommandHandler(
            "adduser",
            adduser
        )
    )


    app.add_handler(
        CommandHandler(
            "deluser",
            deluser
        )
    )


    app.add_handler(
        CommandHandler(
            "users",
            users
        )
    )


    app.add_handler(
        CommandHandler(
            "setlevel",
            setlevel
        )
    )

    app.add_handler(
        CommandHandler(
            "batal",
            customer_cancel
        )
    )


    # =====================================================
    # HIST CALLBACK
    # =====================================================

    app.add_handler(
        CallbackQueryHandler(
            hist_detail_handler,
            pattern=r"^hist_detail:"
        )
    )


    app.add_handler(
        CallbackQueryHandler(
            hist_back_handler,
            pattern=r"^hist_back:"
        )
    )


    app.add_handler(
        CallbackQueryHandler(
            hist_page_handler,
            pattern=r"^hist_page:"
        )
    )


    # Pagination untuk detail RK dan PIU (maksimal 5 ODP per halaman).
    app.add_handler(CallbackQueryHandler(
        odp_page_handler,
        pattern=r"^odp_page:"
    ))

    # =====================================================
    # CUSTOMER MANAGEMENT CALLBACK (OWNER ONLY)
    # =====================================================

    app.add_handler(CallbackQueryHandler(
        customer_manage_callback,
        pattern=r"^customer_(?:add|edit|delete|manage|manage_back)$"
    ))

    app.add_handler(CallbackQueryHandler(
        customer_delete_confirm_callback,
        pattern=r"^customer_delete_(?:confirm|cancel)$"
    ))

    # Callback dan input teks untuk fitur edit port ODP.
    app.add_handler(CallbackQueryHandler(odp_edit_callback, pattern=r"^odpedit_(?:page|port|close):"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, odp_edit_text_handler), group=1)

    # Foto yang dikirim selama sesi /inputdatek dikumpulkan per album lalu diteruskan utuh.
    app.add_handler(MessageHandler(filters.PHOTO, inputdatek_photo_handler))

    # Menangkap balasan teks untuk proses add/edit/delete customer.
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, customer_text_handler))


    # =====================================================
    # GENERAL BUTTON
    # =====================================================

    app.add_handler(
        CallbackQueryHandler(
            button_handler
        )
    )


    # =====================================================
    # AUTO REFRESH + ALERT OTOMATIS
    # =====================================================

    if app.job_queue:

        app.job_queue.run_repeating(
            refresh_data,
            interval=10,
            first=5
        )

        # Cek status ODP dan kelengkapan customer setiap 10 detik.
        app.job_queue.run_repeating(
            auto_alert_job,
            interval=ALERT_CHECK_INTERVAL,
            first=10,
            name="auto_alert_odp_customer"
        )

    else:

        print(
            "⚠️ JobQueue tidak tersedia. "
            "Install dengan: pip install \"python-telegram-bot[job-queue]\""
        )


    # =====================================================
    # RUN
    # =====================================================

    print(
        "Bot berjalan 🚀"
    )


    app.run_polling(
        drop_pending_updates=True
    )


# =========================================================
# RUN
# =========================================================

if __name__ == "__main__":

    main()
