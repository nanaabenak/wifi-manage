from datetime import datetime, date
from typing import Optional, List
import json

from sqlalchemy import Date, Float, ForeignKey, Index, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Voucher(Base, TimestampMixin):
    """Voucher model - represents a bandwidth voucher with associated MAC addresses."""
    __tablename__ = "vouchers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    voucher_code: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    client_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quota_gb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    used_gb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    remaining_gb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    usage_percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    mac_addresses: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array stored as text
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="active", index=True
    )  # active, nearly_full, full, exceeded
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assigned_client_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Relationships
    client: Mapped[Optional["Client"]] = relationship(
        "Client", back_populates="vouchers"
    )
    
    def get_mac_addresses(self) -> List[str]:
        """Get list of MAC addresses from JSON."""
        if not self.mac_addresses:
            return []
        try:
            return json.loads(self.mac_addresses)
        except (json.JSONDecodeError, TypeError):
            return []
    
    def set_mac_addresses(self, macs: List[str]) -> None:
        """Set MAC addresses from list."""
        self.mac_addresses = json.dumps(macs) if macs else None

    __table_args__ = (
        Index("ix_vouchers_status", "status"),
    )

    def recalculate(self):
        """Recalculate derived fields based on quota and used_gb."""
        quota = float(self.quota_gb or 0.0)
        used = float(self.used_gb or 0.0)
        self.remaining_gb = round(quota - used, 2)
        if quota > 0:
            self.usage_percentage = round((used / quota) * 100, 1)
        else:
            self.usage_percentage = 0.0

        # Auto-determine status based on percentage
        if self.usage_percentage > 100:
            self.status = "exceeded"
        elif self.usage_percentage == 100:
            self.status = "full"
        elif self.usage_percentage >= 80:
            self.status = "nearly_full"
        else:
            self.status = "active"

    def __repr__(self):
        return f"<Voucher(id={self.id}, code='{self.voucher_code}', status='{self.status}')>"
