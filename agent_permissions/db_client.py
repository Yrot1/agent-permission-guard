"""
MySQL 数据库连接（SQLAlchemy）

连接参数通过环境变量配置，默认连接本地 ds_data 库。
"""

import os
from pathlib import Path

from sqlalchemy import create_engine, Engine, text
from sqlalchemy.orm import Session

# 自动加载 .env
try:
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    load_dotenv(_env_path)
except ImportError:
    pass

_engine: Engine | None = None


def get_engine() -> Engine:
    """获取 SQLAlchemy Engine 单例"""
    global _engine
    if _engine is None:
        url = (
            f"mysql+pymysql://"
            f"{os.getenv('MYSQL_USER', 'root')}:"
            f"{os.getenv('MYSQL_PASSWORD', 'root')}@"
            f"{os.getenv('MYSQL_HOST', 'localhost')}:"
            f"{os.getenv('MYSQL_PORT', '3306')}/"
            f"{os.getenv('MYSQL_DB', 'ds_data')}"
            f"?charset=utf8mb4"
        )
        _engine = create_engine(url, pool_pre_ping=True)
    return _engine


def execute_sql(sql: str) -> list[dict]:
    """
    执行一条 SQL 并返回结果（仅用于 SELECT 等只读操作）。

    返回 dict 列表，方便 Agent 理解和展示。
    """
    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        if result.returns_rows:
            rows = result.fetchall()
            columns = list(result.keys())
            return [dict(zip(columns, row)) for row in rows]
        conn.commit()
        return []


def execute_write(sql: str) -> int:
    """
    执行写操作（INSERT / UPDATE / DELETE），返回受影响行数。
    """
    engine = get_engine()
    with engine.connect() as conn:
        with conn.begin():
            result = conn.execute(text(sql))
            return result.rowcount


def get_table_schema(table_name: str) -> str:
    """获取表结构信息（供 Agent 理解数据库）"""
    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text(f"SHOW CREATE TABLE `{table_name}`"))
        row = result.fetchone()
        return row[1] if row else ""


def get_all_tables() -> list[str]:
    """获取所有表名"""
    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text("SHOW TABLES"))
        return [row[0] for row in result.fetchall()]