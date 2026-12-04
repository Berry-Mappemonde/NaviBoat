from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AgentQuota(Base):
    __tablename__ = "agent_llm_quota"

    bucket: Mapped[str] = mapped_column(String(72), primary_key=True)
    expires_at: Mapped[int] = mapped_column(BigInteger, primary_key=True, index=True)
    requests: Mapped[int]
    tokens: Mapped[int] = mapped_column(BigInteger)
