# 基础镜像与 PyPI 源可按部署环境替换，见 compose.server.yaml；不传参数时使用官方源。
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
# 构建参数只在构建时生效，不进入运行环境。
ARG PIP_INDEX_URL
ARG PIP_TRUSTED_HOST
RUN pip install --no-cache-dir \
    ${PIP_INDEX_URL:+--index-url "$PIP_INDEX_URL"} \
    ${PIP_TRUSTED_HOST:+--trusted-host "$PIP_TRUSTED_HOST"} \
    -r requirements.txt
RUN useradd --create-home erp
COPY --chown=erp:erp . .
# 智能进货照片的数据卷挂载点；新建卷时继承这里的属主
RUN mkdir -p /app/data/intake && chown -R erp:erp /app/data
USER erp
CMD ["uvicorn", "main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]
