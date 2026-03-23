"""
AndroidSSTnotes — минимальный STT-блокнот для Android.
Непрерывный режим, оффлайн, без рекламы.
Аналог ru.vsms, но чище.
"""

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.label import Label
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.utils import platform

# ── Android-специфичные импорты ──────────────────────
if platform == 'android':
    from jnius import autoclass, PythonJavaClass, java_method
    from android.permissions import request_permissions, Permission
    from android.runnable import run_on_ui_thread

    PythonActivity = autoclass('org.kivy.android.PythonActivity')
    SpeechRecognizer = autoclass('android.speech.SpeechRecognizer')
    RecognizerIntent = autoclass('android.speech.RecognizerIntent')
    Intent = autoclass('android.content.Intent')
    Context = autoclass('android.content.Context')
else:
    # Заглушка для теста UI на ПК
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
                lambda dt: self.app.set_status('\U0001f3a4 Слушаю\u2026'), 0)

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
                lambda dt: self.app.set_status('\u23f3 Обработка\u2026'), 0)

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
class VoiceNoteApp(App):

    def __init__(self, **kw):
        super().__init__(**kw)
        self.is_listening = False
        self.recognizer = None

    # ── UI ─────────────────────────────────────────────
    def build(self):
        self.title = 'VoiceNote'
        Window.clearcolor = (0.09, 0.09, 0.11, 1)

        root = BoxLayout(orientation='vertical',
                         padding=dp(10), spacing=dp(6))

        # Статус
        self.status_lbl = Label(
            text='Готов', size_hint_y=None, height=dp(26),
            color=(0.5, 0.75, 1, 1), font_size=sp(14))
        root.add_widget(self.status_lbl)

        # ── Текстовое поле (всегда редактируемо) ──
        self.text_area = TextInput(
            hint_text='Распознанный текст появится здесь\u2026',
            multiline=True, font_size=sp(16),
            background_color=(0.14, 0.14, 0.17, 1),
            foreground_color=(0.93, 0.93, 0.93, 1),
            cursor_color=(1, 1, 1, 1),
            hint_text_color=(0.35, 0.35, 0.4, 1))
        root.add_widget(self.text_area)

        # Превью (частичный результат)
        self.partial_lbl = Label(
            text='', size_hint_y=None, height=dp(22),
            color=(0.4, 0.65, 0.4, 0.85), font_size=sp(13),
            text_size=(Window.width - dp(20), None),
            halign='left', shorten=True)
        root.add_widget(self.partial_lbl)

        # ── Кнопки ──
        btn_box = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(8))

        self.mic_btn = Button(
            text='\U0001f3a4  \u0421\u0422\u0410\u0420\u0422',
            font_size=sp(18),
            background_color=(0.13, 0.52, 0.26, 1),
            background_normal='')
        self.mic_btn.bind(on_press=self.toggle)
        btn_box.add_widget(self.mic_btn)

        clr_btn = Button(
            text='\u2715  \u041e\u0447\u0438\u0441\u0442\u0438\u0442\u044c',
            font_size=sp(15), size_hint_x=0.4,
            background_color=(0.5, 0.14, 0.14, 1),
            background_normal='')
        clr_btn.bind(on_press=lambda *_: self.clear())
        btn_box.add_widget(clr_btn)

        root.add_widget(btn_box)

        # Инициализация STT
        if platform == 'android':
            request_permissions([Permission.RECORD_AUDIO])
            Clock.schedule_once(lambda dt: self.init_recognizer(), 1.0)

        return root

    # ── Инициализация SpeechRecognizer (Android UI thread) ──

    @run_on_ui_thread
    def init_recognizer(self):
        if platform != 'android':
            return
        activity = PythonActivity.mActivity
        self.recognizer = SpeechRecognizer.createSpeechRecognizer(activity)
        self.listener = STTListener(self)
        self.recognizer.setRecognitionListener(self.listener)
        Clock.schedule_once(lambda dt: self.set_status('Готов'), 0)

    def _make_intent(self):
        intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
        intent.putExtra(
            RecognizerIntent.EXTRA_LANGUAGE_MODEL,
            RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, 'ru-RU')
        intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, True)
        intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        # Оффлайн — использует скачанный языковой пакет
        intent.putExtra(
            'android.speech.extra.PREFER_OFFLINE', True)
        # Увеличенные тайм-ауты тишины (мс)
        intent.putExtra(
            'android.speech.extras.SPEECH_INPUT_MINIMUM_LENGTH_MILLIS',
            30000)
        intent.putExtra(
            'android.speech.extras.SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS',
            3500)
        intent.putExtra(
            'android.speech.extras.SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS',
            3500)
        return intent

    @run_on_ui_thread
    def _start_sr(self):
        if not self.is_listening or not self.recognizer:
            return
        try:
            self.recognizer.startListening(self._make_intent())
        except Exception as e:
            Clock.schedule_once(
                lambda dt: self.set_status(f'Ошибка: {e}'), 0)

    @run_on_ui_thread
    def _stop_sr(self):
        if self.recognizer:
            try:
                self.recognizer.stopListening()
                self.recognizer.cancel()
            except Exception:
                pass

    # ── Кнопка СТАРТ / СТОП ───────────────────────────
    def toggle(self, *_):
        if self.is_listening:
            self.is_listening = False
            self._stop_sr()
            self.mic_btn.text = '\U0001f3a4  СТАРТ'
            self.mic_btn.background_color = (0.13, 0.52, 0.26, 1)
            self.set_status('Остановлено')
            self.partial_lbl.text = ''
        else:
            if platform != 'android':
                self.set_status('\u26a0 STT только на Android')
                return
            self.is_listening = True
            self.mic_btn.text = '\u23f9  СТОП'
            self.mic_btn.background_color = (0.62, 0.16, 0.16, 1)
            self.set_status('\U0001f3a4 Слушаю\u2026')
            self._start_sr()

    # ── Обработчики из STTListener ─────────────────────
    def handle_results(self, text):
        """Финальный результат: дозаписать в блокнот и перезапустить."""
        if text:
            cur = self.text_area.text
            sep = ' ' if cur and not cur.endswith('\n') else ''
            self.text_area.text = cur + sep + text
        self.partial_lbl.text = ''
        if self.is_listening:
            # Перезапуск — зазор ~100 мс, слова не теряются
            Clock.schedule_once(lambda dt: self._start_sr(), 0.1)

    def handle_partial(self, text):
        """Промежуточный результат — превью под блокнотом."""
        self.partial_lbl.text = f'\u2026 {text}' if text else ''

    def handle_error(self, code):
        names = {
            1: 'Сеть', 2: 'Сеть', 3: 'Аудио', 4: 'Сервер',
            5: 'Клиент', 6: 'Тишина', 7: 'Нет совпадений',
            8: 'Занят', 9: 'Нет разрешения'}
        msg = names.get(code, f'#{code}')
        if self.is_listening:
            if code in (6, 7):          # тишина / не разобрал
                self.set_status('\U0001f3a4 Слушаю\u2026 (тишина)')
                Clock.schedule_once(lambda dt: self._start_sr(), 0.15)
            else:                        # серьёзная ошибка
                self.set_status(f'\u26a0 {msg}, перезапуск\u2026')
                Clock.schedule_once(lambda dt: self._start_sr(), 1.0)
        else:
            self.set_status(f'Ошибка: {msg}')

    # ── Утилиты ────────────────────────────────────────
    def set_status(self, msg):
        self.status_lbl.text = msg

    def clear(self):
        self.text_area.text = ''
        self.partial_lbl.text = ''

    # ── Жизненный цикл ────────────────────────────────
    def on_pause(self):
        if self.is_listening:
            self._stop_sr()
        return True

    def on_resume(self):
        if self.is_listening:
            Clock.schedule_once(lambda dt: self._start_sr(), 0.5)

    @run_on_ui_thread
    def _destroy_sr(self):
        if self.recognizer:
            self.recognizer.cancel()
            self.recognizer.destroy()
            self.recognizer = None

    def on_stop(self):
        self.is_listening = False
        if platform == 'android':
            self._destroy_sr()


if __name__ == '__main__':
    VoiceNoteApp().run()