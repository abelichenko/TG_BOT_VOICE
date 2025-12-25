# -*- coding: utf-8 -*-
import os
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
import edge_tts
import logging
import re

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.WARNING  # Изменено с INFO на WARNING
)

# Создаем отдельный логгер для бота
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)  # Уровень INFO только для нашего бота

# Отключаем избыточное логирование библиотек
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('telegram').setLevel(logging.WARNING)
logging.getLogger('telegram.ext').setLevel(logging.WARNING)

# Доступные голоса
VOICES = {
    "🇺🇸👩 Aria (US Female)": "en-US-AriaNeural",
    "🇺🇸👨 Guy (US Male)": "en-US-GuyNeural",
    "🇬🇧👩 Sonia (UK Female)": "en-GB-SoniaNeural",
    "🇬🇧👨 Ryan (UK Male)": "en-GB-RyanNeural",
    "🇦🇺👩 Natasha (AU Female)": "en-AU-NatashaNeural",
    "🇦🇺👨 William (AU Male)": "en-AU-WilliamNeural",
    "🇷🇺👩 Светлана (RU Female)": "ru-RU-SvetlanaNeural",
    "🇷🇺👨 Дмитрий (RU Male)": "ru-RU-DmitryNeural",
    "🇺🇦👩 Поліна (UA Female)": "uk-UA-PolinaNeural",
    "🇺🇦👨 Остап (UA Male)": "uk-UA-OstapNeural",
}

# Хранилище выбранных голосов для каждого пользователя
user_voices = {}

def clean_text_for_tts(text):
    """Очистка текста для правильной озвучки"""
    # Удаляем одиночные точки между словами (чтобы не озвучивались как "точка")
    text = re.sub(r'\s+\.\s+', '. ', text)
    
    # Заменяем множественные точки на многоточие
    text = re.sub(r'\.{3,}', '...', text)
    
    # Удаляем лишние пробелы
    text = re.sub(r'\s+', ' ', text)
    
    # Убираем точки в конце строк, если они идут несколько раз
    text = re.sub(r'\.+$', '.', text.strip())
    
    return text.strip()


class TTSBot:
    def __init__(self, token):
        self.token = token
        self.app = Application.builder().token(token).build()
        
    def get_user_voice(self, user_id):
        """Получить голос пользователя или голос по умолчанию"""
        return user_voices.get(user_id, "en-US-AriaNeural")
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик команды /start"""
        user_id = update.message.chat_id
        current_voice = self.get_user_voice(user_id)
        
        # Найти название голоса
        voice_name = "Aria (US Female)"
        for name, code in VOICES.items():
            if code == current_voice:
                voice_name = name
                break
        
        await update.message.reply_text(
            "👋 Привет! Я бот для озвучки текста.\n\n"
            "📄 Отправь мне .txt файл с текстом (английский/русский/украинский), "
            "и я озвучу его реалистичным голосом!\n\n"
            "💬 Или просто отправь текст сообщением (до 1000 символов)\n\n"
            f"🎵 Текущий голос: {voice_name}\n\n"
            "Команды:\n"
            "/voice - выбрать голос (🇺🇸🇬🇧🇦🇺🇷🇺🇺🇦)\n"
            "/start - показать это меню"
        )
    
    async def voice_menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Показать меню выбора голоса"""
        keyboard = []
        for voice_name in VOICES.keys():
            keyboard.append([InlineKeyboardButton(voice_name, callback_data=f"voice_{voice_name}")])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "🎤 Выберите голос для озвучки:",
            reply_markup=reply_markup
        )
    
    async def voice_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик выбора голоса"""
        query = update.callback_query
        await query.answer()
        
        voice_name = query.data.replace("voice_", "")
        voice_code = VOICES.get(voice_name)
        
        if voice_code:
            user_id = query.message.chat_id
            user_voices[user_id] = voice_code
            
            await query.edit_message_text(
                f"✅ Голос изменен на: {voice_name}\n\n"
                "Теперь отправьте текст или .txt файл для озвучки!"
            )
        else:
            await query.edit_message_text("❌ Ошибка выбора голоса")
    
    async def handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик загруженных документов"""
        document = update.message.document
        user_id = update.message.chat_id
        
        # Проверка типа файла
        if not document.file_name.endswith('.txt'):
            await update.message.reply_text("❌ Пожалуйста, отправьте .txt файл")
            return
        
        file_path = None
        output_file = None
        
        try:
            await update.message.reply_text("⏳ Обрабатываю файл...")
            
            # Скачивание файла
            file = await context.bot.get_file(document.file_id)
            file_path = f"temp_{user_id}.txt"
            await file.download_to_drive(file_path)
            
            # Чтение текста
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
            
            # Очистка текста от проблемных символов
            text = clean_text_for_tts(text)
            
            # Проверка длины текста
            if len(text) > 5000:
                await update.message.reply_text(
                    "⚠️ Текст слишком длинный (макс. 5000 символов). "
                    f"Ваш текст: {len(text)} символов"
                )
                os.remove(file_path)
                return
            
            if not text.strip():
                await update.message.reply_text("❌ Файл пустой")
                os.remove(file_path)
                return
            
            await update.message.reply_text("🎤 Создаю озвучку...")
            
            # Генерация аудио с выбранным голосом
            output_file = f"audio_{user_id}.mp3"
            voice = self.get_user_voice(user_id)
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(output_file)
            
            # Отправка аудио
            await update.message.reply_text("✅ Готово! Отправляю аудио...")
            with open(output_file, 'rb') as audio:
                await update.message.reply_audio(
                    audio=audio,
                    title="Text to Speech",
                    performer="TTS Bot"
                )
            
            # Очистка временных файлов
            os.remove(file_path)
            os.remove(output_file)
            
            logger.info(f"Successfully processed file for user {user_id}")
            
        except Exception as e:
            logger.error(f"Error processing file: {e}")
            await update.message.reply_text(
                f"❌ Произошла ошибка при обработке: {str(e)}"
            )
            # Очистка файлов в случае ошибки
            if file_path and os.path.exists(file_path):
                os.remove(file_path)
            if output_file and os.path.exists(output_file):
                os.remove(output_file)
    
    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Обработчик текстовых сообщений"""
        text = update.message.text
        user_id = update.message.chat_id
        
        if len(text) > 1000:
            await update.message.reply_text(
                "⚠️ Текст слишком длинный для прямой отправки.\n"
                "Отправьте .txt файл для озвучки длинных текстов."
            )
            return
        
        output_file = None
        
        try:
            await update.message.reply_text("🎤 Создаю озвучку...")
            
            # Очистка текста
            cleaned_text = clean_text_for_tts(text)
            
            output_file = f"audio_{user_id}.mp3"
            voice = self.get_user_voice(user_id)
            communicate = edge_tts.Communicate(cleaned_text, voice)
            await communicate.save(output_file)
            
            with open(output_file, 'rb') as audio:
                await update.message.reply_audio(audio=audio)
            
            os.remove(output_file)
            
        except Exception as e:
            logger.error(f"Error processing text: {e}")
            await update.message.reply_text(f"❌ Ошибка: {str(e)}")
            if output_file and os.path.exists(output_file):
                os.remove(output_file)
    
    def run(self):
        """Запуск бота"""
        # Добавление обработчиков
        self.app.add_handler(CommandHandler("start", self.start))
        self.app.add_handler(CommandHandler("voice", self.voice_menu))
        self.app.add_handler(CallbackQueryHandler(self.voice_callback))
        self.app.add_handler(MessageHandler(filters.Document.ALL, self.handle_document))
        self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_text))
        
        # Запуск бота
        logger.info("Bot started...")
        self.app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    # Замените на ваш токен от @BotFather
    BOT_TOKEN = "5256729205:AAFSItGSV1Pepaej9dy_uKWapAPzdCMcthE"
    
    if BOT_TOKEN == "YOUR_BOT_TOKEN_HERE":
        print("❌ Ошибка: Установите токен бота в переменной BOT_TOKEN")
        print("Получите токен у @BotFather в Telegram")
    else:
        bot = TTSBot(BOT_TOKEN)
        bot.run()
