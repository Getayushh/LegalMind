export interface Contract {
  id: string;
  organization_id: string;
  uploaded_by: string;
  title: string;
  original_filename?: string | null;
  contract_type: string;
  counterparty?: string | null;
  effective_date?: string | null;
  expiry_date?: string | null;
  renewal_date?: string | null;
  status: string;
  risk_level?: string | null;
  page_count: number;
  is_synthetic?: boolean;
  document_hash?: string;
  metadata_json?: Record<string, unknown>;
  created_at?: string;
  updated_at?: string;
}

export interface ClauseItem {
  id: string;
  document_id?: string;
  clause_type: string;
  section_title?: string | null;
  clause_text: string;
  page_number: number;
  confidence: number;
  is_ambiguous: boolean;
}

export interface ReviewFinding {
  id: string;
  workflow_id?: string | null;
  clause_id?: string | null;
  category: string;
  severity: "critical" | "high" | "medium" | "low" | "informational" | string;
  description: string;
  evidence_text: string;
  page_number?: number | null;
  related_policy_id?: string | null;
  suggested_action: string;
  confidence: number;
  verification_status: string;
  detected_by: string;
}

export interface WorkflowRun {
  id: string;
  contract_id?: string | null;
  workflow_type: string;
  status: string;
  current_step?: string | null;
  thread_id: string;
  initiated_by: string;
  input_json: Record<string, unknown>;
  output_json: Record<string, unknown>;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface WorkflowEvent {
  id: string;
  event_type: string;
  node_name?: string | null;
  payload: Record<string, unknown>;
  created_at?: string | null;
}

export interface ApprovalRequest {
  id: string;
  workflow_id: string;
  action_type: string;
  requested_by: string;
  payload_json: Record<string, unknown>;
  approval_status: string;
  reviewer_id?: string | null;
  reviewer_comment?: string | null;
  created_at?: string | null;
  reviewed_at?: string | null;
}

export interface Obligation {
  id: string;
  contract_id: string;
  title: string;
  description: string;
  category: string;
  responsible_party?: string | null;
  due_date?: string | null;
  reminder_date?: string | null;
  priority: string;
  status: string;
  source_clause?: string | null;
  source_page?: number | null;
  verification_status: string;
}

export interface PolicyRule {
  id: string;
  playbook_id: string;
  rule_name: string;
  rule_description: string;
  expected_condition: string;
  clause_type: string;
  severity: string;
  preferred_wording?: string | null;
  status: string;
  version: number;
}

export interface Playbook {
  id: string;
  title: string;
  description?: string | null;
  contract_type: string;
  version: number;
  status: string;
  rules: PolicyRule[];
}

export interface AuditLog {
  id: string;
  user_id: string;
  action: string;
  resource_type: string;
  resource_id?: string | null;
  metadata_json: Record<string, unknown>;
  created_at?: string | null;
}

export interface EmailDraft {
  id: string;
  contract_id?: string | null;
  subject: string;
  body: string;
  recipients: string[];
  status: string;
  created_at?: string | null;
}

export interface DashboardSummary {
  kpis: {
    total_contracts: number;
    awaiting_review: number;
    high_risk_contracts: number;
    pending_approvals: number;
    upcoming_renewals: number;
    upcoming_obligations: number;
    overdue_obligations: number;
  };
  risk_distribution: Record<string, number>;
  recent_workflows: {
    id: string;
    contract_id?: string | null;
    workflow_type: string;
    status: string;
    current_step?: string | null;
    started_at?: string | null;
  }[];
}
