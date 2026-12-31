# -*- coding: utf-8 -*-
"""DeletedMessages — кеш удалённых и изменённых сообщений для exteraGram.

Плагин сохраняет локально текст, отправителя, время и тип медиа сообщений,
которые были удалены или изменены в чатах. Просмотр и очистка кеша доступны
из меню чата и из настроек плагина.
"""

__id__ = "deletedmessages"
__name__ = "DeletedMessages"
__description__ = (
    "Кеш удалённых и изменённых сообщений: просмотр истории чата, отправитель, "
    "время удаления, тип медиа, лимит записей на чат в день (10–5000, можно отключить), очистка кеша"
)
__author__ = "Rel1ksProger, DeepSeek V4.1 Flash"
__version__ = "1.1.0"
__icon__ = "msg_delete"
__app_version__ = ">=13.5.0"
__sdk_version__ = ">=1.4.7.2"

import hashlib
import json
import os
import threading
import time
import traceback
import uuid
from typing import Any, List

from base_plugin import BasePlugin, HookResult, MenuItemData, MenuItemType, MethodHook
from client_utils import get_last_fragment, get_messages_controller, get_messages_storage
from hook_utils import find_class
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper
from ui.settings import Divider, Header, Input, Switch, Text

MIN_DAILY_LIMIT = 10
MAX_DAILY_LIMIT = 5000
DEFAULT_DAILY_LIMIT = 100
MAX_RECORDS_PER_CHAT = 5000
MAX_VIEW_ITEMS = 200

AUTHOR_URL = "https://github.com/Rel1ksProger"
REPOSITORY_URL = "https://github.com/Rel1ksProger/DeletedMe55ages"
MODEL_NAME = "DeepSeek V4.1 Flash"

EDIT_UPDATES = (
    "TL_updateEditMessage",
    "TL_updateEditChannelMessage",
)


def _to_int(value, default=0):
    try:
        if value is None:
            return default
        return int(value)
    except Exception:
        return default


def _clamp_limit(raw):
    """Приводит лимит записей на чат в день к диапазону 10..5000."""
    try:
        value = int(str(raw).strip())
    except Exception:
        value = DEFAULT_DAILY_LIMIT
    return max(MIN_DAILY_LIMIT, min(MAX_DAILY_LIMIT, value))


def _message_text(message):
    if message is None:
        return ""
    try:
        value = getattr(message, "message", None)
        return "" if value is None else str(value)
    except Exception:
        return ""


def _simple_class_name(obj):
    if obj is None:
        return ""
    try:
        return str(obj.getClass().getSimpleName())
    except Exception:
        try:
            return type(obj).__name__
        except Exception:
            return ""


def _media_label(media):
    """Короткое название типа медиа для записи в кеше."""
    if media is None:
        return ""
    name = _simple_class_name(media).lower()
    if not name or name in ("tl_messagemediaempty", "messagemediaempty"):
        return ""
    if "photo" in name:
        return "фото"
    if "document" in name:
        doc = None
        try:
            doc = getattr(media, "document", None)
        except Exception:
            pass
        attrs = None
        try:
            attrs = getattr(doc, "attributes", None)
        except Exception:
            pass
        attr_names = []
        voice = False
        if attrs is not None:
            try:
                for i in range(attrs.size()):
                    attr = attrs.get(i)
                    attr_names.append(_simple_class_name(attr).lower())
                    if "audio" in _simple_class_name(attr).lower():
                        try:
                            if bool(getattr(attr, "voice", False)):
                                voice = True
                        except Exception:
                            pass
            except Exception:
                attr_names = []
        if any("sticker" in a for a in attr_names):
            return "стикер"
        if any("animated" in a for a in attr_names):
            return "GIF"
        if voice:
            return "голосовое"
        if any("video" in a for a in attr_names):
            return "видео"
        if any("audio" in a for a in attr_names):
            return "аудио"
        mime = ""
        try:
            mime = str(getattr(doc, "mime_type", "") or "").lower()
        except Exception:
            pass
        if mime.startswith("image/"):
            return "изображение"
        if mime.startswith("video/"):
            return "видео"
        if mime.startswith("audio/"):
            return "аудио"
        return "документ"
    if "geo" in name:
        return "геолокация"
    if "venue" in name:
        return "место"
    if "contact" in name:
        return "контакт"
    if "poll" in name:
        return "опрос"
    if "webpage" in name:
        return "ссылка"
    if "dice" in name:
        return "кубик"
    if "game" in name:
        return "игра"
    if "story" in name:
        return "история"
    return "медиа"


def _is_secret_media(message):
    """Проверяет, что у сообщения исчезающее медиа (view-once или таймер)."""
    if message is None:
        return False
    try:
        media = getattr(message, "media", None)
        media_ttl = _to_int(getattr(media, "ttl_seconds", 0), 0) if media is not None else 0
        msg_cls = _simple_class_name(message).lower()
        if "message_secret" in msg_cls:
            msg_ttl = _to_int(getattr(message, "ttl", 0), 0)
            if msg_ttl > 0 or media_ttl != 0:
                return True
        if media is None or media_ttl == 0:
            return False
        media_cls = _simple_class_name(media).lower()
        return ("photo" in media_cls) or ("document" in media_cls)
    except Exception:
        return False


def _is_media_emptied(message):
    """Медиа уже очищено (photoEmpty/documentEmpty), но ttl_seconds остался."""
    if message is None:
        return False
    try:
        media = getattr(message, "media", None)
        if media is None or _to_int(getattr(media, "ttl_seconds", 0), 0) == 0:
            return False
        media_cls = _simple_class_name(media).lower()
        photo_cls = _simple_class_name(getattr(media, "photo", None)).lower()
        doc_cls = _simple_class_name(getattr(media, "document", None)).lower()
        if "photoempty" in photo_cls or "documentempty" in doc_cls:
            return True
        return ("photoempty" in media_cls) or ("documentempty" in media_cls)
    except Exception:
        return False


def _viewed_banner(media_label):
    """Текст плашки для исчезнувшего после просмотра медиа."""
    label = str(media_label or "").lower()
    if "видео" in label or "круж" in label:
        return "Видео удалено после просмотра"
    if "фото" in label or "изображ" in label:
        return "Фото удалено после просмотра"
    if "голос" in label or "аудио" in label:
        return "Аудио удалено после просмотра"
    return "Медиа удалено после просмотра"


def _dialog_id_from_peer(peer):
    if peer is None:
        return 0
    try:
        uid = _to_int(getattr(peer, "user_id", 0), 0)
        if uid:
            return uid
        cid = _to_int(getattr(peer, "chat_id", 0), 0)
        if cid:
            return -cid
        chid = _to_int(getattr(peer, "channel_id", 0), 0)
        if chid:
            return -chid
    except Exception:
        pass
    return 0


def _peer_type_and_id(peer):
    if peer is None:
        return "", 0
    try:
        uid = _to_int(getattr(peer, "user_id", 0), 0)
        if uid:
            return "user", uid
        cid = _to_int(getattr(peer, "chat_id", 0), 0)
        if cid:
            return "chat", cid
        chid = _to_int(getattr(peer, "channel_id", 0), 0)
        if chid:
            return "channel", chid
    except Exception:
        pass
    return "", 0


def _sender_peer(message):
    if message is None:
        return "", 0
    try:
        peer = getattr(message, "from_id", None)
        if peer is None:
            peer = getattr(message, "peer_id", None)
        return _peer_type_and_id(peer)
    except Exception:
        return "", 0


def _edit_event_key(dialog_id, msg_id, edit_date, old_text, new_text):
    raw = f"{dialog_id}:{msg_id}:{edit_date}:{old_text}\x00{new_text}".encode("utf-8", "replace")
    return "edit:" + hashlib.sha1(raw).hexdigest()


def _format_dt(timestamp):
    ts = _to_int(timestamp, 0)
    if ts <= 0:
        return "—"
    try:
        return time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(ts))
    except Exception:
        return str(ts)


def _shorten(text, limit=70):
    value = str(text or "").replace("\r", " ").replace("\n", " ").strip()
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)].rstrip() + "…"


def _ctx_get(context, key, default=None):
    """Безопасно читает значение из Python dict или Java Map."""
    if context is None:
        return default
    try:
        if isinstance(context, dict):
            return context.get(key, default)
    except Exception:
        pass
    try:
        contains = getattr(context, "containsKey", None)
        if contains is not None:
            if not contains(key):
                return default
            value = context.get(key)
            return default if value is None else value
    except Exception:
        pass
    try:
        value = context.get(key, default)
        return default if value is None else value
    except Exception:
        pass
    try:
        value = context.get(key)
        return default if value is None else value
    except Exception:
        return default


def _selected_account():
    try:
        user_config = find_class("org.telegram.messenger.UserConfig")
        if user_config is not None:
            return _to_int(getattr(user_config, "selectedAccount", 0), 0)
    except Exception:
        pass
    return 0


def _ctx_account(context):
    value = _ctx_get(context, "account", None)
    if value is not None:
        return _to_int(value, 0)
    return _selected_account()


def _extract_dialog_id(context):
    for key in ("dialog_id", "dialogId"):
        value = _ctx_get(context, key, None)
        if value is not None:
            did = _to_int(value, 0)
            if did:
                return did
    message = _ctx_get(context, "message", None)
    if message is not None:
        try:
            did = _to_int(message.getDialogId(), 0)
            if did:
                return did
        except Exception:
            pass
    chat = _ctx_get(context, "chat", None)
    if chat is not None:
        try:
            cid = _to_int(getattr(chat, "id", 0), 0)
            if cid:
                return -abs(cid)
        except Exception:
            pass
    user = _ctx_get(context, "user", None)
    if user is not None:
        try:
            uid = _to_int(getattr(user, "id", 0), 0)
            if uid:
                return uid
        except Exception:
            pass
    fragment = _ctx_get(context, "fragment", None)
    if fragment is not None:
        try:
            did = _to_int(fragment.getDialogId(), 0)
            if did:
                return did
        except Exception:
            pass
    return 0


def _view_context(view):
    try:
        if view is not None:
            ctx = view.getContext()
            if ctx is not None:
                return ctx
    except Exception:
        pass
    return _fragment_context()


def _open_url(context, url):
    """Открывает ссылку встроенным браузером exteraGram, с запасным Intent."""
    if context is None or not url:
        return False
    try:
        browser = find_class("org.telegram.messenger.browser.Browser")
        if browser is not None:
            browser.openUrl(context, url)
            return True
    except Exception:
        pass
    try:
        from android.content import Intent
        from android.net import Uri
        intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        context.startActivity(intent)
        return True
    except Exception:
        return False


def _fragment_context():
    try:
        fragment = get_last_fragment()
    except Exception:
        fragment = None
    if fragment is not None:
        try:
            activity = fragment.getParentActivity()
            if activity is not None:
                return activity
        except Exception:
            pass
        try:
            ctx = fragment.getContext()
            if ctx is not None:
                return ctx
        except Exception:
            pass
    return None


def _resolve_android_context(context):
    android_context = _ctx_get(context, "context", None)
    if android_context is not None:
        return android_context
    fragment = _ctx_get(context, "fragment", None)
    if fragment is not None:
        try:
            activity = fragment.getParentActivity()
            if activity is not None:
                return activity
        except Exception:
            pass
        try:
            ctx = fragment.getContext()
            if ctx is not None:
                return ctx
        except Exception:
            pass
    return _fragment_context()


class CacheStore:
    """Хранилище кеша в JSON-файле (без Android-зависимостей)."""

    def __init__(self, data_dir=None):
        self._lock = threading.RLock()
        self._data_dir = None
        self._path = None
        self._data = self._empty_data()
        if data_dir:
            self.configure(data_dir)

    @staticmethod
    def _empty_data():
        return {"version": 1, "chats": {}, "counters": {}}

    def configure(self, data_dir):
        with self._lock:
            self._data_dir = data_dir
            self._path = os.path.join(data_dir, "cache.json") if data_dir else None
            self._load()

    def _load(self):
        self._data = self._empty_data()
        if not self._path or not os.path.exists(self._path):
            return
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                chats = raw.get("chats")
                counters = raw.get("counters")
                if not isinstance(chats, dict):
                    chats = {}
                if not isinstance(counters, dict):
                    counters = {}
                for key in list(chats.keys()):
                    if not isinstance(chats[key], list):
                        chats.pop(key, None)
                self._data = {"version": 1, "chats": chats, "counters": counters}
        except Exception:
            self._data = self._empty_data()

    def _save(self):
        if not self._path:
            return
        try:
            os.makedirs(self._data_dir, exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self._path)
        except Exception:
            pass

    @staticmethod
    def chat_key(account, dialog_id):
        return f"{_to_int(account, 0)}:{_to_int(dialog_id, 0)}"

    @staticmethod
    def parse_chat_key(key):
        try:
            acc, did = str(key).split(":", 1)
            return _to_int(acc, 0), _to_int(did, 0)
        except Exception:
            return 0, 0

    def _prune_counters_locked(self, today):
        counters = self._data.get("counters", {})
        for key in list(counters.keys()):
            item = counters.get(key)
            if not isinstance(item, dict) or item.get("date") != today:
                counters.pop(key, None)

    def has_event(self, account, dialog_id, event_key):
        key = self.chat_key(account, dialog_id)
        with self._lock:
            records = self._data["chats"].get(key, [])
            for record in records:
                if isinstance(record, dict) and record.get("event_key") == event_key:
                    return True
            return False

    def add_record(self, account, dialog_id, record, daily_limit):
        """Добавляет запись с учётом лимита записей на чат в день.

        daily_limit <= 0 отключает дневной лимит (остаётся только общий
        предел MAX_RECORDS_PER_CHAT записей на чат).
        """
        raw_limit = _to_int(daily_limit, DEFAULT_DAILY_LIMIT)
        limit = _clamp_limit(raw_limit) if raw_limit > 0 else 0
        now = _to_int(record.get("saved_at"), 0) or int(time.time())
        record["saved_at"] = now
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        key = self.chat_key(account, dialog_id)
        with self._lock:
            records = self._data["chats"].setdefault(key, [])
            event_key = record.get("event_key")
            if event_key:
                for existing in records:
                    if isinstance(existing, dict) and existing.get("event_key") == event_key:
                        return False
            counter = self._data["counters"].get(key)
            if not isinstance(counter, dict) or counter.get("date") != today:
                counter = {"date": today, "count": 0}
            used = _to_int(counter.get("count"), 0)
            if limit > 0 and used >= limit:
                return False
            records.append(record)
            if len(records) > MAX_RECORDS_PER_CHAT:
                del records[: len(records) - MAX_RECORDS_PER_CHAT]
            counter["count"] = used + 1
            self._data["counters"][key] = counter
            self._prune_counters_locked(today)
            self._save()
            return True

    def get_records(self, account, dialog_id):
        key = self.chat_key(account, dialog_id)
        with self._lock:
            records = self._data["chats"].get(key, [])
            return [dict(r) for r in reversed(records) if isinstance(r, dict)]

    def get_record(self, account, dialog_id, record_id):
        if not record_id:
            return None
        for record in self.get_records(account, dialog_id):
            if record.get("id") == record_id:
                return record
        return None

    def delete_record(self, account, dialog_id, record_id):
        key = self.chat_key(account, dialog_id)
        with self._lock:
            records = self._data["chats"].get(key)
            if not isinstance(records, list):
                return False
            for i, record in enumerate(records):
                if isinstance(record, dict) and record.get("id") == record_id:
                    del records[i]
                    if not records:
                        self._data["chats"].pop(key, None)
                        self._data["counters"].pop(key, None)
                    self._save()
                    return True
            return False

    def clear_chat(self, account, dialog_id):
        key = self.chat_key(account, dialog_id)
        with self._lock:
            records = self._data["chats"].pop(key, None)
            self._data["counters"].pop(key, None)
            removed = len(records) if isinstance(records, list) else 0
            self._save()
            return removed

    def clear_all(self):
        with self._lock:
            chats = self._data.get("chats", {})
            total = 0
            count_chats = 0
            for key, records in chats.items():
                if isinstance(records, list) and records:
                    total += len(records)
                    count_chats += 1
            self._data = self._empty_data()
            self._save()
            return total, count_chats

    def list_chat_keys(self):
        with self._lock:
            result = []
            for key, records in self._data.get("chats", {}).items():
                if isinstance(records, list) and records:
                    result.append((key, len(records)))
            # сначала чаты с наибольшим числом записей
            result.sort(key=lambda item: (-item[1], item[0]))
            return result

    def total_records(self):
        with self._lock:
            total = 0
            for records in self._data.get("chats", {}).values():
                if isinstance(records, list):
                    total += len(records)
            return total

    def chat_count(self):
        with self._lock:
            count = 0
            for records in self._data.get("chats", {}).values():
                if isinstance(records, list) and records:
                    count += 1
            return count


class MarkMessagesAsDeletedHook(MethodHook):
    """Перехватывает удаление сообщений до очистки базы MessagesStorage."""

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin

    def before_hooked_method(self, param):
        try:
            self._plugin._on_storage_mark_deleted(param)
        except Exception as e:
            self._plugin.log(f"markMessagesAsDeleted hook error: {e}\n{traceback.format_exc()}")


class EmptyMessagesMediaHook(MethodHook):
    """Перехватывает очистку медиа после просмотра или истечения таймера."""

    def __init__(self, plugin):
        super().__init__()
        self._plugin = plugin

    def before_hooked_method(self, param):
        try:
            self._plugin._on_storage_empty_media(param)
        except Exception as e:
            self._plugin.log(f"emptyMessagesMedia hook error: {e}\n{traceback.format_exc()}")


class DeletedMessagesPlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self._store = CacheStore()
        self._data_dir = ""

    def on_plugin_load(self):
        self._init_storage()

        for update_name in EDIT_UPDATES:
            try:
                self.add_hook(update_name)
            except Exception as e:
                self.log(f"Failed to add update hook {update_name}: {e}")

        try:
            storage_cls = find_class("org.telegram.messenger.MessagesStorage")
            if storage_cls is not None:
                try:
                    self.hook_all_methods(
                        storage_cls, "markMessagesAsDeleted", MarkMessagesAsDeletedHook(self)
                    )
                except Exception as e:
                    self.log(f"Failed to hook MessagesStorage.markMessagesAsDeleted: {e}")
                try:
                    self.hook_all_methods(
                        storage_cls, "emptyMessagesMedia", EmptyMessagesMediaHook(self)
                    )
                except Exception as e:
                    self.log(f"Failed to hook MessagesStorage.emptyMessagesMedia: {e}")
            else:
                self.log("MessagesStorage class not found; deletion hooks are not installed")
        except Exception as e:
            self.log(f"Failed to get MessagesStorage class: {e}")

        try:
            self.add_menu_item(
                MenuItemData(
                    menu_type=MenuItemType.CHAT_ACTION_MENU,
                    text="Удалённые сообщения",
                    on_click=self._on_chat_menu_click,
                    item_id="deletedmessages_chat",
                    icon="msg_delete",
                    priority=15,
                )
            )
        except Exception as e:
            self.log(f"Failed to add chat menu item: {e}")

        try:
            self.add_menu_item(
                MenuItemData(
                    menu_type=MenuItemType.MAIN_MENU,
                    text="DeletedMessages: кеш чатов",
                    on_click=self._on_main_menu_click,
                    item_id="deletedmessages_main",
                    icon="msg_delete",
                    priority=10,
                )
            )
        except Exception as e:
            self.log(f"Failed to add main menu item: {e}")

        try:
            BulletinHelper.show_success(f"DeletedMessages v{__version__} активирован")
        except Exception:
            pass

    def _init_storage(self):
        try:
            app_loader = find_class("org.telegram.messenger.ApplicationLoader")
            context = getattr(app_loader, "applicationContext", None) if app_loader is not None else None
            if context is None:
                self.log("ApplicationLoader.applicationContext is unavailable; cache is memory-only")
                return
            files_dir = context.getFilesDir()
            self._data_dir = os.path.join(str(files_dir), "deletedmessages")
            os.makedirs(self._data_dir, exist_ok=True)
            self._store.configure(self._data_dir)
        except Exception as e:
            self.log(f"Storage init failed: {e}\n{traceback.format_exc()}")

    def _get_daily_limit(self):
        try:
            enabled = bool(self.get_setting("daily_limit_enabled", True))
        except Exception:
            enabled = True
        if not enabled:
            return 0
        try:
            raw = self.get_setting("daily_limit", str(DEFAULT_DAILY_LIMIT))
        except Exception:
            raw = DEFAULT_DAILY_LIMIT
        return _clamp_limit(raw)

    # ---------- Перехват удаления ----------

    def _on_storage_mark_deleted(self, param):
        args = getattr(param, "args", None)
        if not args or len(args) < 2:
            return
        raw_dialog_id = _to_int(args[0], 0)
        target = args[1]
        msg_ids = []
        dialog_id = raw_dialog_id
        if isinstance(target, int):
            # Перегрузка markMessagesAsDeleted(long channelId, int mid, ...)
            mid = _to_int(target, 0)
            if raw_dialog_id != 0 and mid > 0:
                dialog_id = -abs(raw_dialog_id)
                msg_ids.append(mid)
        else:
            try:
                size = int(target.size())
                for i in range(size):
                    mid = _to_int(target.get(i), 0)
                    if mid > 0:
                        msg_ids.append(mid)
            except Exception:
                try:
                    for item in target:
                        mid = _to_int(item, 0)
                        if mid > 0:
                            msg_ids.append(mid)
                except Exception:
                    return
        if not dialog_id or not msg_ids:
            return
        storage_obj = getattr(param, "thisObject", None)
        account = 0
        try:
            ca = getattr(storage_obj, "currentAccount", None)
            if ca is not None:
                account = _to_int(ca, 0)
        except Exception:
            account = 0
        saved = self._record_deleted_batch(storage_obj, account, dialog_id, msg_ids)
        if saved > 0:
            try:
                show_toast = bool(self.get_setting("show_toast", True))
            except Exception:
                show_toast = True
            if show_toast:
                try:
                    if saved == 1:
                        BulletinHelper.show_info("Удалённое сообщение сохранено в кеш")
                    else:
                        BulletinHelper.show_info(f"Сохранено удалённых сообщений: {saved}")
                except Exception:
                    pass

    def _on_storage_empty_media(self, param):
        args = getattr(param, "args", None)
        if not args or len(args) < 2:
            return
        dialog_id = _to_int(args[0], 0)
        target = args[1]
        msg_ids = []
        try:
            size = int(target.size())
            for i in range(size):
                mid = _to_int(target.get(i), 0)
                if mid > 0:
                    msg_ids.append(mid)
        except Exception:
            try:
                for item in target:
                    mid = _to_int(item, 0)
                    if mid > 0:
                        msg_ids.append(mid)
            except Exception:
                return
        if not dialog_id or not msg_ids:
            return
        storage_obj = getattr(param, "thisObject", None)
        account = 0
        try:
            ca = getattr(storage_obj, "currentAccount", None)
            if ca is not None:
                account = _to_int(ca, 0)
        except Exception:
            account = 0
        limit = self._get_daily_limit()
        saved_records = []
        for mid in msg_ids:
            event_key = f"{dialog_id}:{mid}:viewed"
            if self._store.has_event(account, dialog_id, event_key):
                continue
            message = self._read_message(storage_obj, account, dialog_id, mid)
            if message is None:
                continue
            if not (_is_secret_media(message) or _is_media_emptied(message)):
                continue
            sender_type, sender_id = _sender_peer(message)
            record = {
                "id": uuid.uuid4().hex[:12],
                "kind": "viewed",
                "msg_id": mid,
                "event_key": event_key,
                "saved_at": int(time.time()),
                "date": _to_int(getattr(message, "date", 0), 0),
                "sender_type": sender_type,
                "sender_id": sender_id,
                "out": bool(getattr(message, "out", False)),
                "text": _message_text(message),
                "media": _media_label(getattr(message, "media", None)),
            }
            if self._store.add_record(account, dialog_id, record, limit):
                saved_records.append(record)
        if saved_records:
            try:
                show_toast = bool(self.get_setting("show_toast", True))
            except Exception:
                show_toast = True
            if show_toast:
                try:
                    if len(saved_records) == 1:
                        banner = _viewed_banner(saved_records[0].get("media"))
                        BulletinHelper.show_info(f"👁 {banner} — сохранено в кеш")
                    else:
                        BulletinHelper.show_info(
                            f"👁 Исчезающих медиа после просмотра сохранено: {len(saved_records)}"
                        )
                except Exception:
                    pass

    def _read_message(self, storage_obj, account, dialog_id, mid):
        candidates = []
        if storage_obj is not None:
            candidates.append(storage_obj)
        try:
            candidates.append(get_messages_storage(account))
        except Exception:
            pass
        for storage in candidates:
            if storage is None:
                continue
            try:
                msg = storage.getMessage(dialog_id, mid)
                if msg is not None:
                    return msg
            except Exception:
                pass
            try:
                msg = storage.getMessageLegit(dialog_id, mid)
                if msg is not None:
                    return msg
            except Exception:
                pass
        return None

    def _record_deleted_batch(self, storage_obj, account, dialog_id, msg_ids):
        limit = self._get_daily_limit()
        saved = 0
        for mid in msg_ids:
            viewed_key = f"{dialog_id}:{mid}:viewed"
            if self._store.has_event(account, dialog_id, viewed_key):
                continue
            event_key = f"{dialog_id}:{mid}:delete"
            if self._store.has_event(account, dialog_id, event_key):
                continue
            message = self._read_message(storage_obj, account, dialog_id, mid)
            if message is None:
                continue
            kind = "deleted"
            if _is_media_emptied(message) and _is_secret_media(message):
                kind = "viewed"
                event_key = viewed_key
            sender_type, sender_id = _sender_peer(message)
            record = {
                "id": uuid.uuid4().hex[:12],
                "kind": kind,
                "msg_id": mid,
                "event_key": event_key,
                "saved_at": int(time.time()),
                "date": _to_int(getattr(message, "date", 0), 0),
                "sender_type": sender_type,
                "sender_id": sender_id,
                "out": bool(getattr(message, "out", False)),
                "text": _message_text(message),
                "media": _media_label(getattr(message, "media", None)),
            }
            if self._store.add_record(account, dialog_id, record, limit):
                saved += 1
        return saved

    # ---------- Перехват изменений ----------

    def on_update_hook(self, update_name: str, account: int, update: Any) -> HookResult:
        try:
            if update_name in EDIT_UPDATES:
                self._handle_edit_update(account, update)
        except Exception as e:
            self.log(f"edit hook error: {e}\n{traceback.format_exc()}")
        return HookResult()

    def _handle_edit_update(self, account, update):
        message = getattr(update, "message", None)
        if message is None:
            return
        mid = _to_int(getattr(message, "id", 0), 0)
        if mid <= 0:
            return
        dialog_id = _dialog_id_from_peer(getattr(message, "peer_id", None))
        if not dialog_id:
            return
        old_message = self._read_message(None, account, dialog_id, mid)
        if old_message is None:
            return
        old_text = _message_text(old_message)
        new_text = _message_text(message)
        if old_text == new_text:
            return
        edit_date = (
            _to_int(getattr(message, "edit_date", 0), 0)
            or _to_int(getattr(message, "date", 0), 0)
            or int(time.time())
        )
        event_key = _edit_event_key(dialog_id, mid, edit_date, old_text, new_text)
        if self._store.has_event(account, dialog_id, event_key):
            return
        sender_type, sender_id = _sender_peer(message)
        record = {
            "id": uuid.uuid4().hex[:12],
            "kind": "edited",
            "msg_id": mid,
            "event_key": event_key,
            "saved_at": int(time.time()),
            "date": _to_int(getattr(message, "date", 0), 0),
            "edit_date": edit_date,
            "sender_type": sender_type,
            "sender_id": sender_id,
            "out": bool(getattr(message, "out", False)),
            "text": new_text,
            "old_text": old_text,
            "media": _media_label(getattr(message, "media", None)),
        }
        self._store.add_record(account, dialog_id, record, self._get_daily_limit())

    # ---------- Отображение ----------

    def _resolve_sender_name(self, account, record):
        if record.get("out"):
            return "Вы"
        stype = record.get("sender_type") or ""
        sid = _to_int(record.get("sender_id"), 0)
        if not sid:
            return "Неизвестный отправитель"
        try:
            controller = get_messages_controller(account)
        except Exception:
            controller = None
        if stype == "user":
            try:
                if controller is not None:
                    user = controller.getUser(sid)
                    if user is not None:
                        user_object = find_class("org.telegram.messenger.UserObject")
                        if user_object is not None:
                            name = user_object.getUserName(user)
                            if name:
                                return str(name)
            except Exception:
                pass
            return f"Пользователь {sid}"
        if stype in ("chat", "channel"):
            try:
                if controller is not None:
                    chat = controller.getChat(sid)
                    if chat is not None and getattr(chat, "title", None):
                        return str(chat.title)
            except Exception:
                pass
            return f"Чат {sid}"
        return "Неизвестный отправитель"

    def _chat_title(self, account, dialog_id):
        if dialog_id > 0:
            return self._resolve_sender_name(
                account, {"sender_type": "user", "sender_id": dialog_id, "out": False}
            )
        if dialog_id < 0:
            return self._resolve_sender_name(
                account, {"sender_type": "channel", "sender_id": -dialog_id, "out": False}
            )
        return "Чат"

    def _short_line(self, account, dialog_id, record):
        kind = record.get("kind")
        if kind == "edited":
            icon = "✏️"
        elif kind == "viewed":
            icon = "👁"
        else:
            icon = "🗑"
        ts = record.get("saved_at") or record.get("edit_date") or record.get("date") or 0
        when = time.strftime("%d.%m %H:%M", time.localtime(_to_int(ts, 0))) if ts else "--"
        sender = self._resolve_sender_name(account, record)
        media = record.get("media") or ""
        if kind == "edited":
            old = _shorten(record.get("old_text") or "", 40)
            new = _shorten(record.get("text") or "", 40)
            body = f"«{old}» → «{new}»"
            if media:
                body = f"[{media}] {body}"
        elif kind == "viewed":
            banner = _viewed_banner(media)
            caption = _shorten(record.get("text") or "", 50)
            body = f"{banner} — {caption}" if caption else banner
        else:
            text = _shorten(record.get("text") or "", 70)
            body = f"[{media}] {text}".strip() if media else text
        if not body:
            body = "(без текста)"
        return f"{icon} {when} · {sender}: {body}"

    def _format_details(self, account, record):
        kind = record.get("kind")
        is_edited = kind == "edited"
        is_viewed = kind == "viewed"
        if is_edited:
            kind_label = "изменено"
            ts_label = "Время правки"
        elif is_viewed:
            kind_label = "удалено после просмотра"
            ts_label = "Время удаления после просмотра"
        else:
            kind_label = "удалено"
            ts_label = "Время удаления"
        saved_at = _to_int(record.get("saved_at") or record.get("edit_date"), 0)
        lines = []
        if is_viewed:
            lines.append(f"👁 {_viewed_banner(record.get('media'))}")
            lines.append("")
        lines.extend([
            f"Тип: {kind_label}",
            f"Отправитель: {self._resolve_sender_name(account, record)}",
        ])
        msg_date = _to_int(record.get("date"), 0)
        if msg_date:
            lines.append(f"Дата сообщения: {_format_dt(msg_date)}")
        if saved_at:
            lines.append(f"{ts_label}: {_format_dt(saved_at)}")
        media = record.get("media") or ""
        if media:
            lines.append(f"Тип медиа: {media}")
        lines.append("")
        if is_edited:
            lines.append("Было:")
            lines.append(record.get("old_text") or "(пусто)")
            lines.append("")
            lines.append("Стало:")
            lines.append(record.get("text") or "(пусто)")
        else:
            lines.append("Текст:")
            lines.append(record.get("text") or "(без текста)")
        return "\n".join(str(line) for line in lines)

    # ---------- Меню чата и главного меню ----------

    def _on_chat_menu_click(self, context):
        try:
            account = _ctx_account(context)
            dialog_id = _extract_dialog_id(context)
            if not dialog_id:
                BulletinHelper.show_error("DeletedMessages: не удалось определить чат")
                return
            android_context = _resolve_android_context(context)
            if android_context is None:
                BulletinHelper.show_error("DeletedMessages: нет контекста для диалога")
                return
            self._show_chat_history(android_context, account, dialog_id)
        except Exception as e:
            self.log(f"chat menu click error: {e}\n{traceback.format_exc()}")
            try:
                BulletinHelper.show_error(f"DeletedMessages: {e}")
            except Exception:
                pass

    def _on_main_menu_click(self, context):
        try:
            account = _ctx_account(context)
            android_context = _resolve_android_context(context)
            if android_context is None:
                BulletinHelper.show_error("DeletedMessages: нет контекста для диалога")
                return
            self._show_cached_chats(android_context, account)
        except Exception as e:
            self.log(f"main menu click error: {e}\n{traceback.format_exc()}")
            try:
                BulletinHelper.show_error(f"DeletedMessages: {e}")
            except Exception:
                pass

    def _show_chat_history(self, android_context, account, dialog_id):
        records = self._store.get_records(account, dialog_id)
        if not records:
            BulletinHelper.show_info("В этом чате пока нет записей DeletedMessages")
            return
        visible = records[:MAX_VIEW_ITEMS]
        lines = [
            f"{i + 1}. {self._short_line(account, dialog_id, rec)}"
            for i, rec in enumerate(visible)
        ]
        builder = AlertDialogBuilder(android_context)
        builder.set_title(f"Удалённые и изменённые ({len(records)})")

        def on_item(dialog, which):
            try:
                dialog.dismiss()
                if 0 <= which < len(visible):
                    self._show_record_details(
                        android_context, account, dialog_id, visible[which].get("id")
                    )
            except Exception as e:
                self.log(f"history item click error: {e}")

        def on_clear(dialog, which):
            try:
                dialog.dismiss()
                self._confirm_clear_chat(android_context, account, dialog_id)
            except Exception as e:
                self.log(f"clear chat click error: {e}")

        builder.set_negative_button("Закрыть", lambda dialog, which: dialog.dismiss())
        builder.set_neutral_button("Очистить чат", on_clear)
        set_items = getattr(builder, "set_items", None)
        if callable(set_items):
            set_items(lines, on_item)
        else:
            builder.set_message("\n".join(lines))
            builder.set_positive_button("Закрыть", lambda dialog, which: dialog.dismiss())
        builder.show()

    def _show_record_details(self, android_context, account, dialog_id, record_id):
        record = self._store.get_record(account, dialog_id, record_id)
        if record is None:
            BulletinHelper.show_error("Запись не найдена")
            return
        kind = record.get("kind")
        is_edited = kind == "edited"
        builder = AlertDialogBuilder(android_context)
        if kind == "viewed":
            builder.set_title(_viewed_banner(record.get("media")))
        elif is_edited:
            builder.set_title("Изменённое сообщение")
        else:
            builder.set_title("Удалённое сообщение")
        builder.set_message(self._format_details(account, record))

        def on_delete(dialog, which):
            dialog.dismiss()
            self._confirm_delete_record(android_context, account, dialog_id, record_id)

        builder.set_positive_button("Закрыть", lambda dialog, which: dialog.dismiss())
        builder.set_negative_button("Удалить запись", on_delete)
        try:
            builder.make_button_red(AlertDialogBuilder.BUTTON_NEGATIVE)
        except Exception:
            pass
        builder.show()

    def _confirm_delete_record(self, android_context, account, dialog_id, record_id):
        builder = AlertDialogBuilder(android_context)
        builder.set_title("Удалить запись?")
        builder.set_message("Запись будет удалена из кеша без возможности восстановления.")

        def on_yes(dialog, which):
            dialog.dismiss()
            removed = self._store.delete_record(account, dialog_id, record_id)
            if removed:
                BulletinHelper.show_success("Запись удалена")
                self._show_chat_history(android_context, account, dialog_id)
            else:
                BulletinHelper.show_error("Запись не найдена")

        builder.set_positive_button("Удалить", on_yes)
        builder.set_negative_button("Отмена", lambda dialog, which: dialog.dismiss())
        try:
            builder.make_button_red(AlertDialogBuilder.BUTTON_POSITIVE)
        except Exception:
            pass
        builder.show()

    def _confirm_clear_chat(self, android_context, account, dialog_id):
        count = len(self._store.get_records(account, dialog_id))
        if count <= 0:
            BulletinHelper.show_info("Кеш этого чата уже пуст")
            return
        builder = AlertDialogBuilder(android_context)
        builder.set_title("Очистить кеш чата?")
        builder.set_message(f"Будет удалено записей: {count}. Действие необратимо.")

        def on_yes(dialog, which):
            dialog.dismiss()
            removed = self._store.clear_chat(account, dialog_id)
            BulletinHelper.show_success(f"Кеш чата очищен (удалено: {removed})")

        builder.set_positive_button("Очистить", on_yes)
        builder.set_negative_button("Отмена", lambda dialog, which: dialog.dismiss())
        try:
            builder.make_button_red(AlertDialogBuilder.BUTTON_POSITIVE)
        except Exception:
            pass
        builder.show()

    def _show_cached_chats(self, android_context, account):
        entries = self._store.list_chat_keys()
        items = []
        resolved = []
        for key, count in entries:
            acc, did = CacheStore.parse_chat_key(key)
            if acc != account:
                continue
            title = self._chat_title(account, did)
            items.append(f"{title} — {count} зап.")
            resolved.append((did, count))
        if not items:
            BulletinHelper.show_info("Кеш DeletedMessages пуст")
            return
        builder = AlertDialogBuilder(android_context)
        builder.set_title("DeletedMessages: чаты с записями")

        def on_item(dialog, which):
            dialog.dismiss()
            try:
                if 0 <= which < len(resolved):
                    did, _cnt = resolved[which]
                    self._confirm_clear_chat(android_context, account, did)
            except Exception as e:
                self.log(f"cached chat item click error: {e}")

        builder.set_negative_button("Закрыть", lambda dialog, which: dialog.dismiss())
        set_items = getattr(builder, "set_items", None)
        if callable(set_items):
            set_items(items, on_item)
        else:
            builder.set_message("\n".join(items))
            builder.set_positive_button("Закрыть", lambda dialog, which: dialog.dismiss())
        builder.show()

    # ---------- Настройки ----------

    def _open_plugin_url(self, view, url):
        context = _view_context(view)
        if context is None:
            context = _fragment_context()
        if not _open_url(context, url):
            try:
                BulletinHelper.show_error("DeletedMessages: не удалось открыть ссылку")
            except Exception:
                pass

    def _on_author_click(self, view=None):
        self._open_plugin_url(view, AUTHOR_URL)

    def _on_repository_click(self, view=None):
        self._open_plugin_url(view, REPOSITORY_URL)

    def _action_clear_one_chat(self, view=None):
        try:
            android_context = _view_context(view)
            if android_context is None:
                BulletinHelper.show_error("DeletedMessages: нет контекста для диалога")
                return
            self._show_cached_chats(android_context, _selected_account())
        except Exception as e:
            self.log(f"clear one chat action error: {e}\n{traceback.format_exc()}")

    def _action_clear_all(self, view=None):
        try:
            android_context = _view_context(view)
            if android_context is None:
                BulletinHelper.show_error("DeletedMessages: нет контекста для диалога")
                return
            total = self._store.total_records()
            chats = self._store.chat_count()
            if total <= 0:
                BulletinHelper.show_info("Кеш DeletedMessages уже пуст")
                return
            builder = AlertDialogBuilder(android_context)
            builder.set_title("Очистить весь кеш?")
            builder.set_message(
                f"Будет удалено записей: {total} (чатов: {chats}). Действие необратимо."
            )

            def on_yes(dialog, which):
                dialog.dismiss()
                removed_total, removed_chats = self._store.clear_all()
                BulletinHelper.show_success(
                    f"Кеш очищен: удалено {removed_total} зап. из {removed_chats} чатов"
                )

            builder.set_positive_button("Очистить", on_yes)
            builder.set_negative_button("Отмена", lambda dialog, which: dialog.dismiss())
            try:
                builder.make_button_red(AlertDialogBuilder.BUTTON_POSITIVE)
            except Exception:
                pass
            builder.show()
        except Exception as e:
            self.log(f"clear all action error: {e}\n{traceback.format_exc()}")

    def create_settings(self) -> List[Any]:
        total = self._store.total_records()
        chats = self._store.chat_count()
        return [
            Header(text="DeletedMessages"),
            Switch(
                key="show_toast",
                text="Уведомление при удалении",
                default=True,
                subtext="Показывать всплывающее уведомление, когда удалённое сообщение или фото после просмотра сохранено в кеш",
                icon="msg_delete",
            ),
            Switch(
                key="daily_limit_enabled",
                text="Ограничивать записи в день",
                default=True,
                subtext="Если выключено, дневной лимит не действует: сохраняются все записи (до 5000 последних на чат)",
                icon="msg_edit",
            ),
            Input(
                key="daily_limit",
                text="Лимит записей на чат в день",
                default="100",
                subtext="От 10 до 5000. Записи сверх лимита за текущий день не сохраняются; лимит можно отключить переключателем выше",
                icon="msg_edit",
            ),
            Divider(),
            Header(text="Кеш"),
            Text(
                text=f"В кеше: {total} записей, чатов: {chats}",
                icon="msg_info",
            ),
            Text(
                text="Очистить кеш выбранного чата",
                subtext="Выбрать чат из списка и удалить его записи",
                icon="msg_delete",
                on_click=self._action_clear_one_chat,
            ),
            Text(
                text="Очистить весь кеш",
                subtext="Удалить все сохранённые записи",
                icon="msg_delete",
                red=True,
                on_click=self._action_clear_all,
            ),
            Divider(),
            Header(text="О плагине"),
            Text(text=f"DeletedMessages v{__version__}", icon="msg_info"),
            Text(
                text="Автор: Rel1ksProger",
                subtext="Открыть профиль на GitHub",
                icon="msg_contacts",
                on_click=self._on_author_click,
            ),
            Text(
                text="Репозиторий: github.com/Rel1ksProger/DeletedMe55ages",
                subtext="Открыть репозиторий на GitHub",
                icon="msg_link",
                on_click=self._on_repository_click,
            ),
            Text(text=f"Модель: {MODEL_NAME}", icon="msg_info"),
        ]
