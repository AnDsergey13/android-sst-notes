"""
AndroidSSTnotes v0.1.4 — STT-блокнот для Android.
Непрерывный режим, оффлайн, без рекламы.
"""

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.label import Label
from kivy.uix.spinner import Spinner, SpinnerOption
from kivy.uix.switch import Switch
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.utils import platform
from kivy.graphics import Color, Rectangle


# ── Словарь языков ──────────────────────────────────
LANGUAGES = {
    'Русский':    'ru-RU',
    'English':    'en-US',
    'Беларуская': 'be-BY',
    'Українська': 'uk-UA',
    'Español':    'es-ES',
    'Deutsch':    'de-DE',
    '中文':       'zh-CN',
}


class DarkSpinnerOption(SpinnerOption):
    """Тёмная опция для выпадающего списка Spinner."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.background_normal = ''
        self.background_color = (0.22, 0.22, 0.28, 1)
        self.color = (0.9, 0.9, 0.95, 1)


# ── Android-специфичные импорты ─────────────────────
if platform == 'android':
    from jnius import autoclass, PythonJavaClass, java_method
    from android.permissions import request_permissions, Permission
    from android.runnable import run_on_ui_thread

    PythonActivity    = autoclass('org.kivy.android.PythonActivity')
    SpeechRecognizer  = autoclass('android.speech.SpeechRecognizer')
    RecognizerIntent  = autoclass('android.speech.RecognizerIntent')
    Intent            = autoclass('android.content.Intent')
    Context           = autoclass('android.content.Context')
    AudioManager      = autoclass('android.media.AudioManager')
    Bundle            = autoclass('android.os.Bundle')
else:
    def run_on_ui_thread(fn):
        return fn


# ═══════════════════════════════════════════════════════
#  RecognitionListener  (Java-интерфейс → Python)
# ═══════════════════════════════════════════════════════
if platform == 'android':

    class STTListener(PythonJavaClass):
        __javainterfaces__ = ['android/speech/RecognitionListener']
        __javacontext__ = 'app'

        def __init__(self, app_instance):
            super().__init__()
            self.app = app_instance

        @java_method('(Landroid/os/Bundle;)V')
        def onReadyForSpeech(self, params):
            Clock.schedule_once(
                lambda dt: self.app.set_status('Слушаю...'), 0)

        @java_method('()V')
        def onBeginningOfSpeech(self):
            pass

        @java_method('(F)V')
        def onRmsChanged(self, rms):
            pass

        @java_method('([B)V')
        def onBufferReceived(self, buf):
            pass

        @java_method('()V')
        def onEndOfSpeech(self):
            Clock.schedule_once(
                lambda dt: self.app.set_status('Обработка...'), 0)

        @java_method('(I)V')
        def onError(self, error):
            Clock.schedule_once(
                lambda dt, e=error: self.app.handle_error(e), 0)

        @java_method('(Landroid/os/Bundle;)V')
        def onResults(self, results):
            matches = results.getStringArrayList(
                SpeechRecognizer.RESULTS_RECOGNITION)
            txt = matches.get(0) if matches and matches.size() > 0 else ''
            Clock.schedule_once(
                lambda dt, t=txt: self.app.handle_results(t), 0)

        @java_method('(Landroid/os/Bundle;)V')
        def onPartialResults(self, results):
            matches = results.getStringArrayList(
                SpeechRecognizer.RESULTS_RECOGNITION)
            txt = matches.get(0) if matches and matches.size() > 0 else ''
            Clock.schedule_once(
                lambda dt, t=txt: self.app.handle_partial(t), 0)

        @java_method('(ILandroid/os/Bundle;)V')
        def onEvent(self, event_type, params):
            pass


# ═══════════════════════════════════════════════════════
#  Основное приложение
# ═══════════════════════════════════════════════════════
class AndroidSSTnotesApp(App):

    def __init__(self, **kw):
        super().__init__(**kw)
        self.is_listening = False
        self.recognizer = None
        self.audio_mgr = None
        self.original_music_volume = -1
        self.current_lang = 'ru-RU'
        self.punctuation_enabled = False
        self.offline_enabled = True       # переключаемый офлайн
        self._root = None

    # ── UI ─────────────────────────────────────────────
    def build(self):
        self.title = 'AndroidSSTnotes'
        Window.clearcolor = (0.09, 0.09, 0.11, 1)
        Window.softinput_mode = 'resize'

        root = BoxLayout(
            orientation='vertical',
            padding=[dp(10), dp(6), dp(10), dp(6)],
            spacing=dp(6))
        self._root = root

        # ── Верхняя панель ──
        top_bar = BoxLayout(
            size_hint_y=None, height=dp(40), spacing=dp(6))

        settings_btn = Button(
            text='=',
            size_hint_x=None, width=dp(42),
            font_size=sp(22), bold=True,
            background_color=(0.2, 0.2, 0.25, 1),
            background_normal='')
        settings_btn.bind(on_press=lambda *_: self.show_settings())
        top_bar.add_widget(settings_btn)

        self.status_lbl = Label(
            text='Готов',
            color=(0.5, 0.75, 1, 1), font_size=sp(14))
        top_bar.add_widget(self.status_lbl)

        clr_btn = Button(
            text='X',
            size_hint_x=None, width=dp(42),
            font_size=sp(18), bold=True,
            background_color=(0.5, 0.14, 0.14, 1),
            background_normal='')
        clr_btn.bind(on_press=lambda *_: self.clear())
        top_bar.add_widget(clr_btn)

        root.add_widget(top_bar)

        # ── Текстовое поле ──
        self.text_area = TextInput(
            hint_text='Распознанный текст появится здесь...',
            multiline=True, font_size=sp(16),
            background_color=(0.14, 0.14, 0.17, 1),
            foreground_color=(0.93, 0.93, 0.93, 1),
            cursor_color=(1, 1, 1, 1),
            hint_text_color=(0.35, 0.35, 0.4, 1))
        root.add_widget(self.text_area)

        # ── Превью (частичный результат) ──
        self.partial_lbl = Label(
            text='', size_hint_y=None, height=dp(22),
            color=(0.4, 0.65, 0.4, 0.85), font_size=sp(13),
            text_size=(Window.width - dp(20), None),
            halign='left', shorten=True)
        root.add_widget(self.partial_lbl)

        # ── Кнопка СТАРТ/СТОП ──
        self.mic_btn = Button(
            text='СТАРТ',
            size_hint_y=None, height=dp(54),
            font_size=sp(18), bold=True,
            background_color=(0.13, 0.52, 0.26, 1),
            background_normal='')
        self.mic_btn.bind(on_press=self.toggle)
        root.add_widget(self.mic_btn)

        # ── Инициализация STT ──
        if platform == 'android':
            def perm_callback(permissions, grants):
                if all(grants):
                    Clock.schedule_once(lambda dt: self.init_recognizer(), 0)
                else:
                    self.set_status('Нет доступа к микрофону!')
            
            request_permissions([Permission.RECORD_AUDIO], perm_callback)
        return root

    # ── Перехват Kivy-settings (F1) ───────────────────
    def open_settings(self, *args):
        self.show_settings()

    # ── Шторка настроек (слева) ───────────────────────
    def show_settings(self):
        panel = ModalView(
            auto_dismiss=True,
            size_hint=(1, 1),
            background='',
            background_color=(0, 0, 0, 0.4))

        anchor = AnchorLayout(anchor_x='left', anchor_y='center')

        drawer = BoxLayout(
            orientation='vertical',
            size_hint_x=0.82, size_hint_y=1,
            padding=dp(16), spacing=dp(14))

        with drawer.canvas.before:
            Color(0.12, 0.12, 0.16, 0.98)
            bg_rect = Rectangle(pos=drawer.pos, size=drawer.size)
        drawer.bind(
            pos=lambda w, p: setattr(bg_rect, 'pos', p),
            size=lambda w, s: setattr(bg_rect, 'size', s))

        # ── Заголовок ──
        drawer.add_widget(Label(
            text='Настройки',
            size_hint_y=None, height=dp(44),
            font_size=sp(20), bold=True,
            color=(0.8, 0.85, 1, 1)))

        # ── Язык распознавания ──
        drawer.add_widget(Label(
            text='Язык распознавания:',
            size_hint_y=None, height=dp(28),
            font_size=sp(14), color=(0.6, 0.6, 0.7, 1),
            halign='left',
            text_size=(dp(260), None)))

        current_name = 'Русский'
        for name, code in LANGUAGES.items():
            if code == self.current_lang:
                current_name = name
                break

        lang_spinner = Spinner(
            text=current_name,
            values=list(LANGUAGES.keys()),
            size_hint_y=None, height=dp(44),
            font_size=sp(15),
            background_color=(0.22, 0.22, 0.28, 1),
            background_normal='',
            color=(0.9, 0.9, 0.95, 1),
            option_cls=DarkSpinnerOption)
        lang_spinner.bind(
            text=lambda s, t: setattr(
                self, 'current_lang',
                LANGUAGES.get(t, 'ru-RU')))
        drawer.add_widget(lang_spinner)

        # ── Пунктуация (Android 13+ / API 33+) ──
        punct_row = BoxLayout(
            size_hint_y=None, height=dp(44), spacing=dp(8))
        punct_row.add_widget(Label(
            text='Пунктуация:',
            font_size=sp(14),
            color=(0.6, 0.6, 0.7, 1)))
        punct_switch = Switch(active=self.punctuation_enabled)
        punct_switch.bind(
            active=lambda s, v: setattr(
                self, 'punctuation_enabled', v))
        punct_row.add_widget(punct_switch)
        drawer.add_widget(punct_row)

        # ── Офлайн-режим (переключаемый) ──
        offline_row = BoxLayout(
            size_hint_y=None, height=dp(44), spacing=dp(8))
        offline_row.add_widget(Label(
            text='Офлайн:',
            font_size=sp(14),
            color=(0.6, 0.6, 0.7, 1)))
        offline_switch = Switch(active=self.offline_enabled)
        offline_switch.bind(
            active=lambda s, v: setattr(
                self, 'offline_enabled', v))
        offline_row.add_widget(offline_switch)
        drawer.add_widget(offline_row)

        # ── подсказка по офлайн + цензуре ──
        drawer.add_widget(Label(
            text=(
                'Если мат цензурируется даже\n'
                'при выкл. настройке в системе -\n'
                'попробуй отключить "Офлайн".\n'
                'Офлайн-модель может игнорировать\n'
                'настройку "Block offensive words".'),
            size_hint_y=None, height=dp(80),
            font_size=sp(11),
            color=(0.55, 0.45, 0.35, 1),
            halign='left', valign='top',
            text_size=(dp(260), dp(80))))

        # Спейсер
        drawer.add_widget(Widget(size_hint_y=1))

        # ── Подсказка: где отключить цензуру ──
        drawer.add_widget(Label(
            text=(
                'Снятие цензуры (проверь ВСЕ):\n'
                '1. Google > Настройки > Голос >\n'
                '   "Скрывать нецензурные" > Выкл\n'
                '2. Настройки > Язык и ввод >\n'
                '   Google Голос. ввод > Выкл\n'
                '3. Samsung Keyboard > Выкл'),
            size_hint_y=None, height=dp(96),
            font_size=sp(11),
            color=(0.45, 0.45, 0.52, 1),
            halign='left', valign='top',
            text_size=(dp(260), dp(96))))

        # ── Закрыть ──
        close_btn = Button(
            text='Закрыть',
            size_hint_y=None, height=dp(44),
            font_size=sp(15),
            background_color=(0.3, 0.3, 0.36, 1),
            background_normal='')
        close_btn.bind(on_press=lambda *_: panel.dismiss())
        drawer.add_widget(close_btn)

        anchor.add_widget(drawer)
        panel.add_widget(anchor)
        panel.open()

    # ── Инициализация SpeechRecognizer (UI-thread) ────
    @run_on_ui_thread
    def init_recognizer(self):
        if platform != 'android':
            return
        try:
            activity = PythonActivity.mActivity
            self.recognizer = \
                SpeechRecognizer.createSpeechRecognizer(activity)
            self.listener = STTListener(self)
            self.recognizer.setRecognitionListener(self.listener)
            self.audio_mgr = \
                activity.getSystemService(Context.AUDIO_SERVICE)
            Clock.schedule_once(
                lambda dt: self.set_status('Готов'), 0)
        except Exception as e:
            # материализуем строку ДО лямбды,
            # потому что Python 3 удаляет 'e' при выходе
            # из except-блока (PEP 3110).
            msg = f'Ошибка инициализации: {e}'
            Clock.schedule_once(
                lambda dt: self.set_status(msg), 0)

    def _make_intent(self):
        intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
        extras = Bundle()

        # Строки
        extras.putString(
            RecognizerIntent.EXTRA_LANGUAGE_MODEL,
            RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        extras.putString(
            RecognizerIntent.EXTRA_LANGUAGE,
            self.current_lang)

        # Булевы
        extras.putBoolean(
            RecognizerIntent.EXTRA_PARTIAL_RESULTS, True)

        if self.offline_enabled:
            extras.putBoolean(
                'android.speech.extra.PREFER_OFFLINE', True)

        # Целые — putInt явно указывает тип!
        extras.putInt(
            RecognizerIntent.EXTRA_MAX_RESULTS, 1)

        if self.punctuation_enabled:
            extras.putInt(
                'android.speech.extra.ENABLE_FORMATTING', 1)

        # Тайм-ауты тишины (мс) — putInt обязательно, числа > 32767!
        extras.putInt(
            'android.speech.extras.SPEECH_INPUT_MINIMUM_LENGTH_MILLIS',
            60000)
        extras.putInt(
            'android.speech.extras.SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS',
            5000)
        extras.putInt(
            'android.speech.extras.SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS',
            4000)

        intent.putExtras(extras)
        return intent

    # ── Мьют / анмьют звуков SpeechRecognizer ─────────
    @run_on_ui_thread
    def _mute_beep(self):
        if not self.audio_mgr:
            return
        try:
            self.original_music_volume = \
                self.audio_mgr.getStreamVolume(
                    AudioManager.STREAM_MUSIC)
            self.audio_mgr.setStreamVolume(
                AudioManager.STREAM_MUSIC, 0, 0)
        except Exception:
            pass

    @run_on_ui_thread
    def _unmute_beep(self):
        if not self.audio_mgr or self.original_music_volume < 0:
            return
        try:
            self.audio_mgr.setStreamVolume(
                AudioManager.STREAM_MUSIC,
                self.original_music_volume, 0)
            self.original_music_volume = -1
        except Exception:
            pass

    # ── Старт / стоп распознавания ────────────────────
    @run_on_ui_thread
    def _start_sr(self):
        if not self.is_listening or not self.recognizer:
            return
        try:
            self.recognizer.startListening(self._make_intent())
        except Exception as e:
            # материализуем строку ДО лямбды
            msg = f'Ошибка STT: {e}'
            Clock.schedule_once(
                lambda dt: self.set_status(msg), 0)

    @run_on_ui_thread
    def _stop_sr(self):
        if self.recognizer:
            try:
                self.recognizer.stopListening()
                self.recognizer.cancel()
            except Exception:
                pass

    # ── Кнопка СТАРТ / СТОП ──────────────────────────
    def toggle(self, *_):
        if self.is_listening:
            self.is_listening = False
            self._stop_sr()
            if platform == 'android':
                Clock.schedule_once(
                    lambda dt: self._unmute_beep(), 0.5)
            self.mic_btn.text = 'СТАРТ'
            self.mic_btn.background_color = \
                (0.13, 0.52, 0.26, 1)
            self.set_status('Остановлено')
            self.partial_lbl.text = ''
        else:
            if platform != 'android':
                self.set_status(
                    'STT доступен только на Android')
                return
            self.is_listening = True
            self.mic_btn.text = 'СТОП'
            self.mic_btn.background_color = \
                (0.62, 0.16, 0.16, 1)
            self.set_status('Запуск...')
            self._mute_beep()
            Clock.schedule_once(
                lambda dt: self._start_sr(), 0.15)

    # ── Обработчики из STTListener ────────────────────
    def handle_results(self, text):
        print(f"[DEBUG+++++++++++++] text='{text}', cursor={self.text_area.cursor}, sel_from={self.text_area.selection_from}")
        if text:
            py_text = text.strip()
            sep = ''

            # Надёжный способ получить позицию курсора в Kivy
            try:
                idx = self.text_area.selection_from
                if idx is None:
                    idx = len(self.text_area.text)
                if idx > 0 and idx <= len(self.text_area.text):
                    prev_char = self.text_area.text[idx - 1]
                    if prev_char not in (' ', '\n', '\t'):
                        sep = ' '
            except Exception:
                # Fallback: просто добавляем пробел
                sep = ' ' if self.text_area.text else ''

            self.text_area.insert_text(sep + py_text)

        self.partial_lbl.text = ''
        if self.is_listening:
            Clock.schedule_once(lambda dt: self._start_sr(), 0.1)

    def handle_partial(self, text):
        self.partial_lbl.text = f'... {text}' if text else ''

    def handle_error(self, code):
        names = {
            1: 'Сеть',  2: 'Сеть',  3: 'Аудио',
            4: 'Сервер', 5: 'Клиент', 6: 'Тишина',
            7: 'Нет совпадений', 8: 'Занят',
            9: 'Нет разрешения'}
        msg = names.get(code, f'#{code}')
        if self.is_listening:
            if code in (6, 7):
                self.set_status('Слушаю... (тишина)')
                Clock.schedule_once(
                    lambda dt: self._start_sr(), 0.15)
            else:
                self.set_status(f'{msg}, перезапуск...')
                Clock.schedule_once(
                    lambda dt: self._start_sr(), 1.0)
        else:
            self.set_status(f'Ошибка: {msg}')

    # ── Утилиты ───────────────────────────────────────
    def set_status(self, msg):
        self.status_lbl.text = msg

    def clear(self):
        self.text_area.text = ''
        self.partial_lbl.text = ''

    # ── Жизненный цикл ───────────────────────────────
    def on_pause(self):
        if self.is_listening:
            self._stop_sr()
        self._unmute_beep()
        return True

    def on_resume(self):
        if self.is_listening:
            self._mute_beep()
            Clock.schedule_once(
                lambda dt: self._start_sr(), 0.5)

    @run_on_ui_thread
    def _destroy_sr(self):
        if self.recognizer:
            self.recognizer.cancel()
            self.recognizer.destroy()
            self.recognizer = None

    def on_stop(self):
        self.is_listening = False
        self._unmute_beep()
        if platform == 'android':
            self._destroy_sr()


if __name__ == '__main__':
    AndroidSSTnotesApp().run()