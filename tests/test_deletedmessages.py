# -*- coding: utf-8 -*-
"""Локальные тесты DeletedMessages без Android/exteraGram (SDK-модули заменяются заглушками)."""

import importlib.util
import os
import shutil
import sys
import tempfile
import types
import unittest


# ---------------------------------------------------------------------------
# Заглушки модулей SDK exteraGram
# ---------------------------------------------------------------------------

bulletin_calls = []


class _BasePluginStub:
    def __init__(self):
        self.id = "deletedmessages"
        self._settings = {}
        self._logs = []
        self.hooks = []
        self.method_hooks = []
        self.menu_items = []

    def get_setting(self, key, default=None):
        return self._settings.get(key, default)

    def log(self, message):
        self._logs.append(str(message))

    def add_hook(self, name, match_substring=False, priority=0):
        self.hooks.append((name, match_substring, priority))

    def hook_all_methods(self, cls, method_name, hook, priority=None):
        self.method_hooks.append((cls, method_name, hook))

    def add_menu_item(self, data):
        self.menu_items.append(data)
        return data.item_id or "item"


class _HookResult:
    def __init__(self, strategy=None):
        self.strategy = strategy


class _MenuItemData:
    def __init__(self, menu_type, text, on_click, item_id=None, icon=None, subtext=None,
                 condition=None, priority=0, on_long_click=None):
        self.menu_type = menu_type
        self.text = text
        self.on_click = on_click
        self.item_id = item_id
        self.icon = icon
        self.priority = priority


class _MenuItemType:
    MESSAGE_CONTEXT_MENU = "message_context_menu"
    CHAT_ACTION_MENU = "chat_action_menu"
    MAIN_MENU = "main_menu"


class _MethodHook:
    pass


class _BulletinHelper:
    @staticmethod
    def show_info(message, fragment=None):
        bulletin_calls.append(("info", message))

    @staticmethod
    def show_success(message, fragment=None):
        bulletin_calls.append(("success", message))

    @staticmethod
    def show_error(message, fragment=None):
        bulletin_calls.append(("error", message))


class _AlertDialogBuilder:
    BUTTON_POSITIVE = -1
    BUTTON_NEGATIVE = -2
    BUTTON_NEUTRAL = -3

    def __init__(self, context, *args, **kwargs):
        self.context = context
        self.title = None
        self.message = None
        self.items = None
        self.listener = None
        self.buttons = {}
        self.shown = False

    def set_title(self, title):
        self.title = title
        return self

    def set_message(self, message):
        self.message = message
        return self

    def set_positive_button(self, text, listener=None):
        self.buttons["positive"] = (text, listener)
        return self

    def set_negative_button(self, text, listener=None):
        self.buttons["negative"] = (text, listener)
        return self

    def set_neutral_button(self, text, listener=None):
        self.buttons["neutral"] = (text, listener)
        return self

    def set_items(self, items, listener=None):
        self.items = list(items)
        self.listener = listener
        return self

    def make_button_red(self, button_type):
        return self

    def show(self):
        self.shown = True
        return self

    def dismiss(self):
        pass


class _Header:
    def __init__(self, text):
        self.text = text


class _Divider:
    def __init__(self, text=None):
        self.text = text


class _Switch:
    def __init__(self, key, text, default, subtext=None, icon=None):
        self.key = key
        self.text = text
        self.default = default


class _Input:
    def __init__(self, key, text, default="", subtext=None, icon=None):
        self.key = key
        self.text = text
        self.default = default


class _Text:
    def __init__(self, text, subtext=None, icon=None, accent=False, red=False, on_click=None):
        self.text = text
        self.subtext = subtext
        self.icon = icon
        self.on_click = on_click


def _install_stubs():
    base_plugin = types.ModuleType("base_plugin")
    base_plugin.BasePlugin = _BasePluginStub
    base_plugin.HookResult = _HookResult
    base_plugin.MenuItemData = _MenuItemData
    base_plugin.MenuItemType = _MenuItemType
    base_plugin.MethodHook = _MethodHook

    client_utils = types.ModuleType("client_utils")
    client_utils.get_last_fragment = lambda: None
    client_utils.get_messages_controller = lambda account=None: None
    client_utils.get_messages_storage = lambda account=None: None

    hook_utils = types.ModuleType("hook_utils")
    hook_utils.find_class = lambda name: None

    ui_pkg = types.ModuleType("ui")
    ui_pkg.__path__ = []

    ui_alert = types.ModuleType("ui.alert")
    ui_alert.AlertDialogBuilder = _AlertDialogBuilder

    ui_bulletin = types.ModuleType("ui.bulletin")
    ui_bulletin.BulletinHelper = _BulletinHelper

    ui_settings = types.ModuleType("ui.settings")
    ui_settings.Header = _Header
    ui_settings.Divider = _Divider
    ui_settings.Switch = _Switch
    ui_settings.Input = _Input
    ui_settings.Text = _Text

    sys.modules["base_plugin"] = base_plugin
    sys.modules["client_utils"] = client_utils
    sys.modules["hook_utils"] = hook_utils
    sys.modules["ui"] = ui_pkg
    sys.modules["ui.alert"] = ui_alert
    sys.modules["ui.bulletin"] = ui_bulletin
    sys.modules["ui.settings"] = ui_settings


def _load_plugin_module():
    _install_stubs()
    here = os.path.dirname(os.path.abspath(__file__))
    plugin_path = os.path.join(here, "..", "src", "deletedmessages.py")
    spec = importlib.util.spec_from_file_location("deletedmessages_under_test", plugin_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Вспомогательные фейки
# ---------------------------------------------------------------------------

class FakePeer:
    def __init__(self, user_id=0, chat_id=0, channel_id=0):
        self.user_id = user_id
        self.chat_id = chat_id
        self.channel_id = channel_id


class FakeClass:
    def __init__(self, name):
        self._name = name

    def getSimpleName(self):
        return self._name


class FakeJavaObject:
    def __init__(self, class_name):
        self._class = FakeClass(class_name)

    def getClass(self):
        return self._class


class FakeMedia(FakeJavaObject):
    def __init__(self, class_name, document=None, photo=None, ttl_seconds=0):
        super().__init__(class_name)
        self.document = document
        self.photo = photo
        self.ttl_seconds = ttl_seconds


class FakeMessage:
    def __init__(self, mid, dialog_peer, text="", date=1000, media=None, from_id=None,
                 out=False, edit_date=0, ttl=0):
        self.id = mid
        self.peer_id = dialog_peer
        self.message = text
        self.date = date
        self.media = media
        self.from_id = from_id if from_id is not None else dialog_peer
        self.out = out
        self.edit_date = edit_date
        self.ttl = ttl


class FakeArrayList(list):
    def size(self):
        return len(self)

    def get(self, index):
        return self[index]


class FakeStorage:
    def __init__(self, messages=None, account=0):
        self.messages = dict(messages or {})
        self.currentAccount = account

    def getMessage(self, dialog_id, mid):
        return self.messages.get((int(dialog_id), int(mid)))


class FakeParam:
    def __init__(self, args, this_object):
        self.args = args
        self.thisObject = this_object


# ---------------------------------------------------------------------------
# Тесты
# ---------------------------------------------------------------------------

class DeletedMessagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load_plugin_module()

    def setUp(self):
        bulletin_calls.clear()
        self.tmp = tempfile.mkdtemp(prefix="dm_test_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_metadata(self):
        self.assertEqual(self.mod.__id__, "deletedmessages")
        self.assertEqual(self.mod.__name__, "DeletedMessages")
        self.assertEqual(self.mod.__author__, "Rel1ksProger, DeepSeek V4.1 Flash")
        self.assertEqual(self.mod.__version__, "1.1.0")
        self.assertEqual(self.mod.__app_version__, ">=13.5.0")
        self.assertEqual(self.mod.__sdk_version__, ">=1.4.7.2")

    def test_clamp_limit(self):
        clamp = self.mod._clamp_limit
        self.assertEqual(clamp("1"), 10)
        self.assertEqual(clamp("10"), 10)
        self.assertEqual(clamp("250"), 250)
        self.assertEqual(clamp("1000"), 1000)
        self.assertEqual(clamp("1500"), 1500)
        self.assertEqual(clamp("5000"), 5000)
        self.assertEqual(clamp("5001"), 5000)
        self.assertEqual(clamp("abc"), 100)
        self.assertEqual(clamp(None), 100)

    def test_media_label(self):
        label = self.mod._media_label
        self.assertEqual(label(None), "")
        self.assertEqual(label(FakeMedia("TL_messageMediaPhoto")), "фото")
        self.assertEqual(label(FakeMedia("TL_messageMediaGeo")), "геолокация")
        self.assertEqual(label(FakeMedia("TL_messageMediaDocument")), "документ")
        doc = types.SimpleNamespace(
            attributes=FakeArrayList([FakeJavaObject("TL_documentAttributeSticker")]),
            mime_type="application/x-tgsticker",
        )
        self.assertEqual(label(FakeMedia("TL_messageMediaDocument", doc)), "стикер")
        doc2 = types.SimpleNamespace(
            attributes=FakeArrayList([FakeJavaObject("TL_documentAttributeAudio")]),
            mime_type="audio/ogg",
        )
        self.assertEqual(label(FakeMedia("TL_messageMediaDocument", doc2)), "аудио")

    def test_dialog_id_from_peer(self):
        fn = self.mod._dialog_id_from_peer
        self.assertEqual(fn(FakePeer(user_id=42)), 42)
        self.assertEqual(fn(FakePeer(chat_id=7)), -7)
        self.assertEqual(fn(FakePeer(channel_id=9)), -9)
        self.assertEqual(fn(None), 0)

    def test_extract_dialog_id(self):
        fn = self.mod._extract_dialog_id
        self.assertEqual(fn({"dialog_id": -100123}), -100123)
        self.assertEqual(fn({"dialogId": 55}), 55)
        msg = FakeMessage(1, FakePeer(user_id=7), "hi")
        obj = types.SimpleNamespace(getDialogId=lambda: -777)
        self.assertEqual(fn({"message": obj}), -777)

    def test_store_limit_and_dedupe(self):
        store = self.mod.CacheStore(self.tmp)
        base = {"saved_at": 1700000000, "text": "a", "media": ""}
        for i in range(12):
            rec = dict(base, id=f"r{i}", event_key=f"e{i}", msg_id=i)
            added = store.add_record(0, 10, rec, 10)
            self.assertEqual(added, i < 10)
        self.assertEqual(store.total_records(), 10)
        # дубликат события не добавляется
        dup = dict(base, id="dup", event_key="e0", msg_id=999)
        self.assertFalse(store.add_record(0, 10, dup, 10))
        # следующая дата снова разрешает записи
        nxt = dict(base, id="next", event_key="e_next", saved_at=1700086400)
        self.assertTrue(store.add_record(0, 10, nxt, 10))

    def test_store_limit_can_be_disabled(self):
        store = self.mod.CacheStore(self.tmp)
        for i in range(25):
            rec = {"id": f"n{i}", "event_key": f"ne{i}", "saved_at": 1700000000, "text": "a"}
            self.assertTrue(store.add_record(0, 12, rec, 0))
        self.assertEqual(store.total_records(), 25)
        # и при None лимит не применяется
        rec = {"id": "n25", "event_key": "ne25", "saved_at": 1700000000, "text": "b"}
        self.assertTrue(store.add_record(0, 12, rec, None))
        self.assertEqual(store.total_records(), 26)

    def test_store_delete_clear_and_persist(self):
        store = self.mod.CacheStore(self.tmp)
        store.add_record(0, 5, {"id": "a", "event_key": "ea", "saved_at": 1700000000}, 100)
        store.add_record(0, 5, {"id": "b", "event_key": "eb", "saved_at": 1700000001}, 100)
        store.add_record(1, -9, {"id": "c", "event_key": "ec", "saved_at": 1700000002}, 100)
        self.assertEqual([r["id"] for r in store.get_records(0, 5)], ["b", "a"])
        self.assertTrue(store.delete_record(0, 5, "a"))
        self.assertFalse(store.delete_record(0, 5, "missing"))
        self.assertEqual([r["id"] for r in store.get_records(0, 5)], ["b"])
        # перезагрузка из файла
        store2 = self.mod.CacheStore(self.tmp)
        self.assertEqual(store2.total_records(), 2)
        self.assertEqual(store2.chat_count(), 2)
        removed = store2.clear_chat(0, 5)
        self.assertEqual(removed, 1)
        self.assertEqual(store2.total_records(), 1)
        total, chats = store2.clear_all()
        self.assertEqual((total, chats), (1, 1))
        store3 = self.mod.CacheStore(self.tmp)
        self.assertEqual(store3.total_records(), 0)

    def test_plugin_load_registers_hooks_and_menu(self):
        plugin = self.mod.DeletedMessagesPlugin()
        storage_cls = object()
        self.mod.find_class = lambda name: storage_cls if name == "org.telegram.messenger.MessagesStorage" else None
        plugin.on_plugin_load()
        hook_names = [h[0] for h in plugin.hooks]
        self.assertIn("TL_updateEditMessage", hook_names)
        self.assertIn("TL_updateEditChannelMessage", hook_names)
        hooked_methods = [h[1] for h in plugin.method_hooks]
        self.assertIn("markMessagesAsDeleted", hooked_methods)
        self.assertIn("emptyMessagesMedia", hooked_methods)
        types_ = [m.menu_type for m in plugin.menu_items]
        self.assertIn("chat_action_menu", types_)
        self.assertIn("main_menu", types_)
        self.assertEqual(plugin._get_daily_limit(), 100)

    def test_delete_hook_saves_deleted_message(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        user = FakePeer(user_id=111)
        msg = FakeMessage(77, user, "секретный текст", date=1700000100,
                          media=FakeMedia("TL_messageMediaPhoto"))
        storage = FakeStorage({(-100, 77): msg}, account=0)
        self.mod.get_messages_storage = lambda account=None: storage
        param = FakeParam([-100, FakeArrayList([77, 78])], storage)
        plugin._on_storage_mark_deleted(param)
        records = plugin._store.get_records(0, -100)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["kind"], "deleted")
        self.assertEqual(rec["msg_id"], 77)
        self.assertEqual(rec["text"], "секретный текст")
        self.assertEqual(rec["media"], "фото")
        self.assertEqual(rec["sender_type"], "user")
        self.assertEqual(rec["sender_id"], 111)
        # повторный вызов не дублирует запись
        plugin._on_storage_mark_deleted(param)
        self.assertEqual(len(plugin._store.get_records(0, -100)), 1)

    def test_delete_hook_single_message_overload(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        peer = FakePeer(channel_id=555)
        msg = FakeMessage(10, peer, "канал", from_id=peer)
        storage = FakeStorage({(-555, 10): msg}, account=2)
        self.mod.get_messages_storage = lambda account=None: storage
        param = FakeParam([555, 10, True, True], storage)
        plugin._on_storage_mark_deleted(param)
        records = plugin._store.get_records(2, -555)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["text"], "канал")

    def test_delete_respects_daily_limit_and_toast_setting(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        plugin._settings["daily_limit"] = "10"
        plugin._settings["show_toast"] = True
        storage = FakeStorage({}, account=0)
        for i in range(1, 13):
            storage.messages[(-5, i)] = FakeMessage(i, FakePeer(channel_id=5), f"msg{i}")
        self.mod.get_messages_storage = lambda account=None: storage
        param = FakeParam([-5, FakeArrayList(list(range(1, 13)))], storage)
        plugin._on_storage_mark_deleted(param)
        self.assertEqual(len(plugin._store.get_records(0, -5)), 10)
        self.assertTrue(any(kind == "info" for kind, _ in bulletin_calls))

    def test_delete_hook_saves_all_when_daily_limit_disabled(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        plugin._settings["daily_limit_enabled"] = False
        plugin._settings["daily_limit"] = "10"
        self.assertEqual(plugin._get_daily_limit(), 0)
        storage = FakeStorage({}, account=0)
        for i in range(1, 13):
            storage.messages[(-6, i)] = FakeMessage(i, FakePeer(channel_id=6), f"msg{i}")
        self.mod.get_messages_storage = lambda account=None: storage
        param = FakeParam([-6, FakeArrayList(list(range(1, 13)))], storage)
        plugin._on_storage_mark_deleted(param)
        self.assertEqual(len(plugin._store.get_records(0, -6)), 12)

    def test_edit_hook_saves_old_and_new_text(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        peer = FakePeer(user_id=321)
        old_msg = FakeMessage(5, peer, "старый текст", date=1000, from_id=peer)
        new_msg = FakeMessage(5, peer, "новый текст", date=1000, from_id=peer, edit_date=1234)
        storage = FakeStorage({(321, 5): old_msg}, account=0)
        self.mod.get_messages_storage = lambda account=None: storage
        update = types.SimpleNamespace(message=new_msg)
        result = plugin.on_update_hook("TL_updateEditMessage", 0, update)
        self.assertIsNotNone(result)
        records = plugin._store.get_records(0, 321)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["kind"], "edited")
        self.assertEqual(rec["old_text"], "старый текст")
        self.assertEqual(rec["text"], "новый текст")
        self.assertEqual(rec["edit_date"], 1234)
        # повторный тот же update не создаёт дубликат
        plugin.on_update_hook("TL_updateEditMessage", 0, update)
        self.assertEqual(len(plugin._store.get_records(0, 321)), 1)

    def test_format_details_and_short_line(self):
        plugin = self.mod.DeletedMessagesPlugin()
        record = {
            "kind": "deleted", "saved_at": 1700000000, "date": 1699999000,
            "sender_type": "user", "sender_id": 42, "out": False,
            "text": "привет\nмир", "media": "фото",
        }
        self.mod.find_class = lambda name: None
        self.mod.get_messages_controller = lambda account=None: None
        details = plugin._format_details(0, record)
        self.assertIn("Тип: удалено", details)
        self.assertIn("Тип медиа: фото", details)
        self.assertIn("привет\nмир", details)
        line = plugin._short_line(0, 42, record)
        self.assertIn("🗑", line)
        self.assertIn("фото", line)

    def test_empty_media_hook_saves_viewed_photo(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        peer = FakePeer(user_id=111)
        media = FakeMedia("TL_messageMediaPhoto", ttl_seconds=0x7FFFFFFF)
        msg = FakeMessage(88, peer, "отпуск", date=1700000200, media=media, from_id=peer)
        storage = FakeStorage({(111, 88): msg}, account=0)
        self.mod.get_messages_storage = lambda account=None: storage
        param = FakeParam([111, FakeArrayList([88])], storage)
        plugin._on_storage_empty_media(param)
        records = plugin._store.get_records(0, 111)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["kind"], "viewed")
        self.assertEqual(rec["media"], "фото")
        self.assertEqual(rec["text"], "отпуск")
        self.assertTrue(any("Фото удалено после просмотра" in text for kind, text in bulletin_calls if kind == "info"))
        # повторный вызов не дублирует запись
        plugin._on_storage_empty_media(param)
        self.assertEqual(len(plugin._store.get_records(0, 111)), 1)

    def test_empty_media_hook_ignores_regular_media(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        peer = FakePeer(user_id=222)
        media = FakeMedia("TL_messageMediaPhoto", ttl_seconds=0)
        msg = FakeMessage(89, peer, "обычное фото", date=1700000300, media=media, from_id=peer)
        storage = FakeStorage({(222, 89): msg}, account=0)
        self.mod.get_messages_storage = lambda account=None: storage
        param = FakeParam([222, FakeArrayList([89])], storage)
        plugin._on_storage_empty_media(param)
        self.assertEqual(plugin._store.total_records(), 0)
        self.assertEqual([c for c in bulletin_calls if c[0] == "info"], [])

    def test_viewed_media_has_banner_in_list_and_details(self):
        plugin = self.mod.DeletedMessagesPlugin()
        self.mod.find_class = lambda name: None
        self.mod.get_messages_controller = lambda account=None: None
        record = {
            "kind": "viewed", "saved_at": 1700000000, "date": 1699999000,
            "sender_type": "user", "sender_id": 42, "out": False,
            "text": "отпуск", "media": "фото",
        }
        line = plugin._short_line(0, 42, record)
        self.assertIn("👁", line)
        self.assertIn("Фото удалено после просмотра", line)
        details = plugin._format_details(0, record)
        self.assertIn("Фото удалено после просмотра", details)
        self.assertIn("удалено после просмотра", details)
        self.assertEqual(self.mod._viewed_banner("фото"), "Фото удалено после просмотра")
        self.assertEqual(self.mod._viewed_banner("видео"), "Видео удалено после просмотра")
        self.assertEqual(self.mod._viewed_banner(""), "Медиа удалено после просмотра")

    def test_delete_hook_skips_duplicate_after_viewed(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        peer = FakePeer(user_id=333)
        media = FakeMedia("TL_messageMediaPhoto", ttl_seconds=0x7FFFFFFF)
        msg = FakeMessage(90, peer, "", date=1700000400, media=media, from_id=peer)
        storage = FakeStorage({(333, 90): msg}, account=0)
        self.mod.get_messages_storage = lambda account=None: storage
        plugin._on_storage_empty_media(FakeParam([333, FakeArrayList([90])], storage))
        plugin._on_storage_mark_deleted(FakeParam([333, FakeArrayList([90])], storage))
        records = plugin._store.get_records(0, 333)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["kind"], "viewed")

    def test_create_settings_returns_items(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        items = plugin.create_settings()
        texts = [getattr(i, "text", "") or "" for i in items]
        self.assertTrue(any("Очистить весь кеш" in t for t in texts))
        self.assertTrue(any("Лимит" in t for t in texts))
        switches = [i for i in items if isinstance(i, _Switch)]
        self.assertTrue(any(s.key == "daily_limit_enabled" and s.default is True for s in switches))
        self.assertTrue(any("DeepSeek V4.1 Flash" in t for t in texts))

    def test_about_links_open_github(self):
        plugin = self.mod.DeletedMessagesPlugin()
        plugin._store = self.mod.CacheStore(self.tmp)
        opened = []

        class FakeBrowser:
            @staticmethod
            def openUrl(context, url):
                opened.append((context, url))

        class FakeView:
            def __init__(self, context):
                self._context = context

            def getContext(self):
                return self._context

        self.mod.find_class = lambda name: FakeBrowser if name == "org.telegram.messenger.browser.Browser" else None
        items = plugin.create_settings()
        by_text = {getattr(i, "text", ""): i for i in items}
        author = by_text["Автор: Rel1ksProger"]
        repo = by_text["Репозиторий: github.com/Rel1ksProger/DeletedMe55ages"]
        self.assertTrue(callable(author.on_click))
        self.assertTrue(callable(repo.on_click))
        ctx = object()
        view = FakeView(ctx)
        author.on_click(view)
        repo.on_click(view)
        self.assertEqual(opened, [
            (ctx, "https://github.com/Rel1ksProger"),
            (ctx, "https://github.com/Rel1ksProger/DeletedMe55ages"),
        ])


if __name__ == "__main__":
    unittest.main()
