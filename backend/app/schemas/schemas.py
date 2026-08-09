from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


# --- Client Schemas ---

class ClientBase(BaseModel):
    username: str
    full_name: Optional[str] = None
    auth_method: str = "account"
    status: str = "offline"
    mac_address: Optional[str] = None
    ip_address: Optional[str] = None
    device_serial_number: Optional[str] = None
    phone_number: Optional[str] = None
    notes: Optional[str] = None


class ClientCreate(ClientBase):
    additional_ips: Optional[List[str]] = None
    quota_gb: Optional[float] = None


class ClientUpdate(BaseModel):
    username: Optional[str] = None
    full_name: Optional[str] = None
    auth_method: Optional[str] = None
    status: Optional[str] = None
    mac_address: Optional[str] = None
    ip_address: Optional[str] = None
    device_serial_number: Optional[str] = None
    phone_number: Optional[str] = None
    notes: Optional[str] = None


class ClientResponse(ClientBase):
    id: int
    created_at: datetime
    updated_at: datetime
    device_count: Optional[int] = 0
    total_usage_mb: Optional[float] = 0.0

    model_config = {"from_attributes": True}


class ClientDetailResponse(ClientResponse):
    devices: List["DeviceResponse"] = []
    vouchers: List["VoucherResponse"] = []


class BulkEditRequest(BaseModel):
    client_ids: List[int]
    status: Optional[str] = None
    auth_method: Optional[str] = None


class AddIPsRequest(BaseModel):
    ip_addresses: List[str]


# --- Device Schemas ---

class DeviceBase(BaseModel):
    mac_address: str
    ip_address: Optional[str] = None
    device_name: Optional[str] = None


class DeviceCreate(DeviceBase):
    client_id: int


class DeviceResponse(DeviceBase):
    id: int
    client_id: int
    first_seen: Optional[datetime] = None
    last_seen: Optional[datetime] = None

    model_config = {"from_attributes": True}


# --- Voucher Schemas ---

class VoucherBase(BaseModel):
    voucher_code: str
    client_name: str
    amount: float
    quota_gb: float
    start_date: Optional[str] = None
    mac_addresses: list[str] = []
    notes: Optional[str] = None


class VoucherCreate(VoucherBase):
    pass


class VoucherUpdate(BaseModel):
    voucher_code: Optional[str] = None
    client_name: Optional[str] = None
    amount: Optional[float] = None
    quota_gb: Optional[float] = None
    start_date: Optional[str] = None
    mac_addresses: Optional[list[str]] = None
    notes: Optional[str] = None


class VoucherMACUsage(BaseModel):
    mac_address: str
    upload_mb: float = 0.0
    download_mb: float = 0.0
    total_mb: float = 0.0


class VoucherDetailResponse(BaseModel):
    id: int
    voucher_code: str
    client_name: str
    amount: float
    quota_gb: float
    used_gb: float
    remaining_gb: float
    usage_percentage: float
    status: str
    start_date: Optional[str] = None
    mac_addresses: list[str] = []
    mac_usage: list[VoucherMACUsage] = []
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class VoucherResponse(BaseModel):
    id: int
    voucher_code: str
    client_name: str
    amount: float
    quota_gb: float
    used_gb: float
    remaining_gb: float
    usage_percentage: float
    status: str
    start_date: Optional[str] = None
    mac_count: int = 0
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Traffic Schemas ---

class TrafficLogResponse(BaseModel):
    id: int
    client_id: Optional[int] = None
    device_id: Optional[int] = None
    username: Optional[str] = None
    mac_address: Optional[str] = None
    ip_address: Optional[str] = None
    ssid: Optional[str] = None
    access_point: Optional[str] = None
    online_time: Optional[datetime] = None
    offline_time: Optional[datetime] = None
    duration: Optional[str] = None
    traffic_mb: float
    created_at: datetime

    model_config = {"from_attributes": True}


class TrafficMatchRequest(BaseModel):
    client_id: int


# --- Upload Schemas ---

class UploadHistoryResponse(BaseModel):
    id: int
    filename: str
    file_type: str
    upload_date: datetime
    total_rows: int
    imported_rows: int
    skipped_rows: int
    duplicate_rows: int
    unmatched_rows: int
    status: str
    error_message: Optional[str] = None

    model_config = {"from_attributes": True}


class UploadTaskResponse(BaseModel):
    task_id: str
    status: str
    progress: float = 0.0
    message: str = ""
    upload_id: Optional[int] = None


# --- Dashboard Schemas ---

class DashboardStats(BaseModel):
    total_clients: int = 0
    online_clients: int = 0
    offline_clients: int = 0
    total_devices: int = 0
    total_account_users: int = 0
    total_voucher_users: int = 0
    active_vouchers: int = 0
    expired_vouchers: int = 0
    exceeded_quotas: int = 0
    total_bandwidth_mb: float = 0.0
    today_bandwidth_mb: float = 0.0
    weekly_bandwidth_mb: float = 0.0
    monthly_bandwidth_mb: float = 0.0


class ChartDataPoint(BaseModel):
    label: str
    value: float
    extra: Optional[str] = None


class AlertItem(BaseModel):
    id: int
    type: str  # warning, critical, danger, info
    message: str
    entity_type: str  # voucher, client
    entity_id: int
    timestamp: datetime


# --- Settings Schemas ---

class SettingResponse(BaseModel):
    key: str
    value: str
    description: str

    model_config = {"from_attributes": True}


class SettingUpdate(BaseModel):
    key: str
    value: str


class BulkSettingsUpdate(BaseModel):
    settings: List[SettingUpdate]


# --- Report Schemas ---

class ReportRequest(BaseModel):
    report_type: str  # daily, weekly, monthly, voucher_usage, client, network_summary, top_consumers
    format: str = "csv"  # csv, xlsx, pdf
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class ReportResponse(BaseModel):
    filename: str
    report_type: str
    format: str
    generated_at: datetime
    download_url: str


# --- AI Schemas ---

class AIQueryRequest(BaseModel):
    query: str
    model: Optional[str] = None


class AIQueryResponse(BaseModel):
    response: str
    model_used: str
    query: str
    data_context: Optional[dict] = None


class AIModelInfo(BaseModel):
    id: str
    name: str
    description: Optional[str] = None


# --- Common ---

class PaginatedResponse(BaseModel):
    items: List = []
    total: int = 0
    page: int = 1
    page_size: int = 50
    total_pages: int = 0


class MessageResponse(BaseModel):
    message: str
    success: bool = True


# Update forward references
ClientDetailResponse.model_rebuild()
