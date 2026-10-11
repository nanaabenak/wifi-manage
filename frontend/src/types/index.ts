// ==================== Client Types ====================
export interface Client {
  id: number;
  username: string;
  full_name: string | null;
  auth_method: string;
  status: string;
  mac_address: string | null;
  ip_address: string | null;
  device_serial_number: string | null;
  phone_number: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  device_count?: number;
  total_usage_mb?: number;
}

export interface ClientCreate {
  username: string;
  full_name?: string;
  auth_method?: string;
  status?: string;
  mac_address?: string;
  ip_address?: string;
  device_serial_number?: string;
  phone_number?: string;
  notes?: string;
  additional_ips?: string[];
  quota_gb?: number;
}

export interface ClientUpdate extends Partial<ClientCreate> {}

// ==================== Device Types ====================
export interface Device {
  id: number;
  client_id: number;
  mac_address: string;
  ip_address: string | null;
  device_name: string | null;
  first_seen: string | null;
  last_seen: string | null;
}

// ==================== Voucher Types ====================
export interface Voucher {
  id: number;
  voucher_code: string;
  client_name: string;
  amount: number;
  quota_gb: number;
  used_gb: number;
  remaining_gb: number;
  usage_percentage: number;
  status: string;
  start_date: string | null;
  mac_count: number;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface VoucherMACUsage {
  mac_address: string;
  upload_mb: number;
  download_mb: number;
  total_mb: number;
}

export interface VoucherDetail extends Voucher {
  mac_addresses: string[];
  mac_usage: VoucherMACUsage[];
}

export interface VoucherCreate {
  voucher_code: string;
  client_name: string;
  amount: number;
  quota_gb: number;
  start_date?: string;
  mac_addresses?: string[];
  notes?: string;
}

export interface VoucherUpdate extends Partial<VoucherCreate> {}

export interface VoucherStats {
  total_vouchers: number;
  active_vouchers: number;
  nearly_full_vouchers: number;
  full_vouchers: number;
  exceeded_vouchers: number;
  total_quota_gb: number;
  total_used_gb: number;
  total_remaining_gb: number;
  total_revenue: number;
}

// ==================== Traffic Types ====================
export interface TrafficLog {
  id: number;
  client_id: number | null;
  device_id: number | null;
  username: string | null;
  mac_address: string | null;
  ip_address: string | null;
  ssid: string | null;
  access_point: string | null;
  online_time: string | null;
  offline_time: string | null;
  duration: string | null;
  traffic_mb: number;
  created_at: string;
}

// ==================== Upload Types ====================
export interface UploadHistory {
  id: number;
  filename: string;
  file_type: string;
  upload_date: string;
  total_rows: number;
  imported_rows: number;
  skipped_rows: number;
  duplicate_rows: number;
  unmatched_rows: number;
  status: string;
  error_message: string | null;
}

export interface UploadTask {
  task_id: string;
  status: string;
  progress: number;
  message: string;
  upload_id: number | null;
}

// ==================== Dashboard Types ====================
export interface DashboardStats {
  total_clients: number;
  online_clients: number;
  offline_clients: number;
  total_devices: number;
  total_account_users: number;
  total_voucher_users: number;
  active_vouchers: number;
  expired_vouchers: number;
  exceeded_quotas: number;
  total_bandwidth_mb: number;
  today_bandwidth_mb: number;
  weekly_bandwidth_mb: number;
  monthly_bandwidth_mb: number;
}

export interface ChartDataPoint {
  label: string;
  value: number;
  extra?: string;
}

export interface AlertItem {
  id: number;
  type: string;
  message: string;
  entity_type: string;
  entity_id: number;
  timestamp: string;
}

// ==================== Settings Types ====================
export interface Setting {
  key: string;
  value: string;
  description: string;
}

// ==================== Report Types ====================
export interface ReportRequest {
  report_type: string;
  format: string;
  start_date?: string;
  end_date?: string;
}

export interface ReportResponse {
  filename: string;
  report_type: string;
  format: string;
  generated_at: string;
  download_url: string;
}

// ==================== AI Types ====================
export interface AIQueryRequest {
  query: string;
  model?: string;
}

export interface AIQueryResponse {
  response: string;
  model_used: string;
  query: string;
}

export interface AIModel {
  id: string;
  name: string;
  description?: string;
}

// ==================== Common Types ====================
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface MessageResponse {
  message: string;
  success: boolean;
}

export interface BackupInfo {
  filename: string;
  size: number;
  created_at: string;
}

// ==================== Auth Types ====================
export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  username: string;
  role: string;
  must_change_password: boolean;
}

export interface CustomerLoginRequest {
  email: string;
  password: string;
}

export interface CustomerRegisterRequest {
  email: string;
  password: string;
  full_name?: string;
  phone?: string;
}

export interface CustomerTokenResponse {
  access_token: string;
  token_type: string;
  role: string;
  email: string;
  full_name: string;
  customer_id: number;
}

export interface CustomerProfile {
  id: number;
  email: string;
  phone: string | null;
  full_name: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface AuthUser {
  role: 'admin' | 'customer' | string;
  /** Admin username or customer email — used for display fallbacks */
  username: string;
  email?: string;
  full_name?: string;
  customer_id?: number;
  must_change_password?: boolean;
}

// ==================== Customer domain (API shapes) ====================
export interface CustomerPayment {
  id: number;
  customer_id?: number;
  plan_id: number;
  subscription_id: number | null;
  amount: string | number;
  currency: string;
  method: string;
  status: string;
  transaction_reference: string;
  paystack_reference?: string | null;
  manual_reference: string | null;
  manual_note?: string | null;
  review_note?: string | null;
  authorization_url?: string | null;
  confirmed_at?: string | null;
  status_changed_at?: string | null;
  created_at: string;
}

export interface CustomerSubscription {
  id: number;
  customer_id?: number;
  plan_id: number;
  service_type: string;
  status: string;
  provisioning_state?: string;
  quota_mb: number | null;
  used_mb: string | number | null;
  remaining_mb?: string | number | null;
  max_devices?: number;
  starts_at: string | null;
  ends_at: string | null;
  created_at?: string;
  last_error?: string | null;
}

export interface UsageSummary {
  subscription_id: number;
  quota_mb: number | null;
  used_mb: number;
  remaining_mb: number | null;
  source: string;
  live_sync_enabled: boolean;
  last_synced_at: string | null;
  message: string | null;
}

export interface UsageSnapshot {
  id: number;
  subscription_id: number;
  captured_at: string;
  used_mb: string | number;
  source: string;
}

export interface AccessState {
  subscription_id: number;
  status: string;
  is_usable: boolean;
  reasons: string[];
  quota_mb: number | null;
  used_mb: number;
  remaining_mb: number | null;
  ends_at: string | null;
  can_renew: boolean;
  renew_plan_id: number;
  device_slots: number;
  devices_online: number;
  network_revocation_supported: boolean;
  client_disconnect_supported: boolean;
  message: string | null;
}

export interface SubscriptionDevice {
  id: number;
  subscription_id: number;
  mac_normalized: string;
  mac_display: string | null;
  ip_address: string | null;
  device_name: string | null;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
  connected_at: string | null;
  disconnected_at: string | null;
  total_traffic_mb: string | number;
}

export interface Plan {
  id: number;
  code: string;
  name: string;
  description: string | null;
  service_type: string;
  price_amount: string | number;
  currency: string;
  quota_mb: number | null;
  validity_hours: number;
  max_devices: number;
  allow_custom_voucher_code: boolean;
  is_published: boolean;
  is_active: boolean;
  sort_order: number;
}

export interface ManualPaymentInstructions {
  title: string;
  payment_number: string | null;
  payment_provider: string | null;
  account_name: string | null;
  account_number: string | null;
  bank_name: string | null;
  momo_number: string | null;
  momo_name: string | null;
  instructions: string;
  delivery_sla_hours?: number;
}

export interface VoucherLookupResult {
  quota_mb: number | null;
  used_mb: number;
  remaining_mb: number | null;
  expires_at: string | null;
  status: string;
}
