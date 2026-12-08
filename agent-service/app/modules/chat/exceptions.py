from app.core.exceptions import ApplicationError


class ChatBusyError(ApplicationError):
    """同一会话已有聊天流在执行。"""

    status_code = 409
    code = "CHAT_BUSY"
    message = "该会话正在生成回复，请稍后再试"


class InterruptConsumedError(ApplicationError):
    """请求恢复的中断已经不在待恢复集合中。"""

    status_code = 409
    code = "INTERRUPT_CONSUMED"
    message = "该确认已处理，请刷新会话"


__all__ = ["ChatBusyError", "InterruptConsumedError"]
