import logging
import json
import os
import uuid
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, MessageHandler, filters, CommandHandler, ContextTypes, ConversationHandler, CallbackQueryHandler
)
from telegram.error import BadRequest

# --- 1. CẤU HÌNH BOT & DB ---
BOT_TOKEN = "8397804032:AAEEiTPsrh2e_l49RIjO4AKXhGT0FgWG3lY" 
BOT_USERNAME = "sharelinkvip_bot"
TARGET_CHANNEL = "@kenhlistvideo"  # Kênh cần kiểm tra

DB_FILE = 'video_links.json' 
GATHERING_VIDEOS = 1 

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# --- 2. DB & CHECK KÊNH ---

def load_db():
    if not os.path.exists(DB_FILE):
        return {}
    with open(DB_FILE, 'r') as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, 'w') as f:
        json.dump(data, f, indent=4)

async def check_subscription(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Kiểm tra xem người dùng đã tham gia kênh/nhóm mục tiêu chưa."""
    try:
        member = await context.bot.get_chat_member(TARGET_CHANNEL, user_id)
        return member.status in ['member', 'creator', 'administrator']
    except BadRequest as e:
        logger.error(f"Lỗi khi kiểm tra kênh: {e}")
        return False
    except Exception as e:
        logger.error(f"Lỗi không xác định khi kiểm tra thành viên: {e}")
        return False

# --- 3. GIAO DIỆN CHÍNH ---

def get_user_keyboard():
    """Tạo Inline Keyboard cho tất cả người dùng."""
    keyboard = [
        [InlineKeyboardButton("🎬 Tạo Bộ Video Mới", callback_data='start_batch')],
    ]
    return InlineKeyboardMarkup(keyboard)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lệnh /start — kiểm tra kênh và xử lý link deep link."""
    user_id = update.effective_user.id
    
    # --- Kiểm tra đã tham gia kênh chưa ---
    if not await check_subscription(user_id, context):
        invite_link = f"https://t.me/{TARGET_CHANNEL.lstrip('@')}"
        await update.message.reply_markdown(
            "❌ **Yêu cầu Bắt buộc:**\n\n"
            f"Vui lòng tham gia kênh để sử dụng bot.\n"
            f"🔗 [Bấm vào đây để tham gia]({invite_link})"
        )
        return

    # --- Nếu có tham số deep link thì gửi video ---
    args = context.args 
    if args:
        custom_slug = args[0] 
        db = load_db()
        file_data = db.get(custom_slug)
        
        if file_data and 'file_ids' in file_data:
            await update.message.reply_text(f"Đang gửi {len(file_data['file_ids'])} video...")
            for file_id in file_data['file_ids']:
                try:
                    await context.bot.send_video(chat_id=update.effective_chat.id, video=file_id)
                except Exception as e:
                    logger.error(f"Lỗi gửi video {file_id}: {e}")
            return
        else:
            await update.message.reply_text(f"❌ Không tìm thấy bộ video '{custom_slug}'.")
            return

    # --- Nếu không có deep link: hiển thị menu tạo video ---
    await update.message.reply_text(
        "👋 Chào mừng bạn!\n\nBạn có thể tạo bộ video của riêng mình và nhận link chia sẻ.",
        reply_markup=get_user_keyboard()
    )

# --- 4. LOGIC TẠO BỘ VIDEO ---

async def handle_start_batch_trigger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bắt đầu quá trình gửi nhiều video."""
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        chat_id = query.message.chat_id
        await query.edit_message_text("🎬 Bắt đầu gửi bộ video.")
    else:
        chat_id = update.effective_chat.id
        await context.bot.send_message(chat_id, "🎬 Bắt đầu gửi bộ video.")

    context.user_data['file_ids_batch'] = []
    await context.bot.send_message(chat_id, "📤 Gửi tất cả video bạn muốn gộp.\nKhi gửi xong, gõ **/done** để tạo link.")
    return GATHERING_VIDEOS


async def handle_incoming_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Lưu video vào danh sách."""
    file_id = update.message.video.file_id
    context.user_data.setdefault('file_ids_batch', []).append(file_id)

    try:
        await update.message.delete()
    except Exception as e:
        logger.warning(f"Không thể xóa tin nhắn video: {e}")

    await context.bot.send_message(
        update.effective_user.id,
        f"✅ Đã thêm video. Tổng: {len(context.user_data['file_ids_batch'])} video."
    )
    return GATHERING_VIDEOS


async def create_batch_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tạo link chia sẻ bộ video."""
    user_id = update.effective_user.id
    file_ids = context.user_data.get('file_ids_batch', [])
    
    if not file_ids:
        await update.message.reply_text("❌ Bạn chưa gửi video nào. Hủy tạo link.")
        return ConversationHandler.END

    db = load_db()
    custom_slug = uuid.uuid4().hex[:8]
    while custom_slug in db:
        custom_slug = uuid.uuid4().hex[:8]

    db[custom_slug] = {
        'file_ids': file_ids,
        'created_by': user_id,
        'count': len(file_ids),
        'date': update.message.date.isoformat()
    }
    save_db(db)

    sharing_link = f"https://t.me/{BOT_USERNAME}?start={custom_slug}"

    await context.bot.send_message(
        chat_id=user_id,
        text=(
            f"🎉 **Đã tạo bộ video gồm {len(file_ids)} video!**\n\n"
            f"🔗 **Link chia sẻ của bạn:**\n`{sharing_link}`"
        ),
        parse_mode='Markdown'
    )

    context.user_data.pop('file_ids_batch', None)
    return ConversationHandler.END


# --- 5. CHẠY BOT ---

def main():
    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))

    conv_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(handle_start_batch_trigger, pattern='^start_batch$'),
            CommandHandler('start_batch', handle_start_batch_trigger),
        ],
        states={
            GATHERING_VIDEOS: [
                MessageHandler(filters.VIDEO & ~filters.COMMAND, handle_incoming_video)
            ]
        },
        fallbacks=[
            CommandHandler('done', create_batch_link),
            CommandHandler('cancel', lambda u, c: (
                u.message.reply_text("❌ Đã hủy."),
                c.user_data.pop('file_ids_batch', None),
                ConversationHandler.END
            ))
        ],
    )

    application.add_handler(conv_handler)

    logger.info("Bot đang chạy...")
    application.run_polling(poll_interval=3)


if __name__ == "__main__":
    main()
