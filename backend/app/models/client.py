from datetime import datetime
from typing import List, Optional

from sqlalchemy import Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Client(Base, TimestampMixin):
    """Network client model - represents a user on the network."""
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    auth_method: Mapped[str] = mapped_column(
        String(50), nullable=False, default="account", index=True
    )  # 'account' or 'voucher'
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="offline", index=True
    )  # 'online', 'offline', 'disabled'
    mac_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    device_serial_number: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    phone_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    devices: Mapped[List["Device"]] = relationship(
        "Device", back_populates="client", cascade="all, delete-orphan"
    )
    vouchers: Mapped[List["Voucher"]] = relationship(
        "Voucher", back_populates="client", cascade="all, delete-orphan"
    )
    traffic_logs: Mapped[List["TrafficLog"]] = relationship(
        "TrafficLog", back_populates="client", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_clients_mac_address_ip", "mac_address", "ip_address"),
    )

    def __repr__(self):
        return f"<Client(id={self.id}, username='{self.username}', auth_method='{self.auth_method}')>"
