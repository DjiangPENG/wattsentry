class ApplicationError(Exception):
    """应用业务异常基类"""

    # 子类只需要覆盖这三个属性，就能定义一种新的业务异常
    status_code: int = 500                # 默认状态码
    code: str = "APPLICATION_ERROR"       # 默认异常code
    message: str = "服务器内部错误"        # 默认异常提示
