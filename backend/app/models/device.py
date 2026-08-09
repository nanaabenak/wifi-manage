from datetime import datetime
from typing import Optional

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Device(Base):
    """Device model - represents a network device belonging to a client."""
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mac_address: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    device_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_seen: Mapped[Optional[datetime]] = mapped_column(nullable=True)
    last_seen: Mapped[Optional[datetime]] = mapped_column(nullable=True)

    # Relationships
    client: Mapped["Client"] = relationship("Client", back_populates="devices")
    traffic_logs: Mapped[list["TrafficLog"]] = relationship(
        "TrafficLog", back_populates="device", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_devices_mac_ip", "mac_address", "ip_address"),
    )

    def __repr__(self):
        return f"<Device(id={self.id}, mac='{self.mac_address}', client_id={self.client_id})>"
