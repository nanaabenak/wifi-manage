from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class TrafficLog(Base):
    """Traffic log model - represents a single network traffic record."""
    __tablename__ = "traffic_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    client_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True
    )
    device_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    username: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    mac_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    ssid: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    access_point: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    online_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    offline_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duration: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    traffic_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fingerprint: Mapped[Optional[str]] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    upload_batch_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("upload_history.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.utcnow(),
        nullable=False,
    )

    # Relationships
    client: Mapped[Optional["Client"]] = relationship(
        "Client", back_populates="traffic_logs"
    )
    device: Mapped[Optional["Device"]] = relationship(
        "Device", back_populates="traffic_logs"
    )
    upload_batch: Mapped[Optional["UploadHistory"]] = relationship(
        "UploadHistory", back_populates="traffic_logs"
    )

    __table_args__ = (
        Index("ix_traffic_logs_online_time", "online_time"),
        Index("ix_traffic_logs_client_online", "client_id", "online_time"),
    )

    def __repr__(self):
        return f"<TrafficLog(id={self.id}, mac='{self.mac_address}', traffic_mb={self.traffic_mb})>"
