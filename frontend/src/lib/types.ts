export interface Profile {
  display_name: string;
  bio: string;
  avatar_url: string;
  avatar_color: string;
  cultural_background: string;
  communication_style: string;
  preferred_language: string;
  pronouns: string;
  timezone: string;
}

export interface Preferences {
  theme: "dark" | "light";
  allow_ai_facilitation: boolean;
  ai_intervention_style: "minimal" | "balanced" | "proactive";
  allow_read_receipts: boolean;
  allow_typing_indicators: boolean;
  show_online_status: boolean;
  notify_invitations: boolean;
  notify_messages: boolean;
  notify_ai_insights: boolean;
  data_retention_days: number;
}

export interface ConsentRecord {
  id: string;
  scope: string;
  granted: boolean;
  version: string;
  context_ref?: string | null;
  created_at: string;
}

export interface UserMe {
  id: string;
  email: string;
  username: string;
  is_verified: boolean;
  is_admin?: boolean;
  is_root_admin?: boolean;
  onboarding_completed: boolean;
  created_at: string;
  profile: Profile;
  preferences: Preferences;
  consents: ConsentRecord[];
}

export interface UserSummary {
  id: string;
  username: string;
  display_name: string;
  avatar_url: string;
  avatar_color: string;
  online: boolean;
}

export interface Reaction {
  id: string;
  user_id: string;
  emoji: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  room_id: string;
  sender_user_id: string | null;
  sender_name: string;
  sender_avatar_color: string;
  sender_type: "user" | "ai" | "system";
  content: string;
  reply_to_id: string | null;
  delivery_status: string;
  metadata_json: Record<string, any>;
  is_edited: boolean;
  is_deleted: boolean;
  reactions: Reaction[];
  created_at: string;
  updated_at: string;
}

export interface RoomSummary {
  id: string;
  room_type: "sanctuary" | "direct" | "bridge";
  title: string;
  conversation_id: string;
  mode: string;
  is_frozen_for_safety: boolean;
  is_terminated?: boolean;
  ai_enabled: boolean;
  unread_count: number;
  last_message_preview: string;
  last_message_at: string | null;
  ai_pending?: boolean;
  participants: Array<{
    user_id: string;
    display_name: string;
    avatar_color?: string;
    online: boolean;
  }>;
}

export interface CheckIn {
  id: string;
  mood_label: string;
  intensity: number;
  energy_level: number;
  note: string;
  tags: string[];
  created_at: string;
}

export interface JournalEntry {
  id: string;
  title: string;
  prompt_used: string;
  content: string;
  mood_tag: string;
  ai_reflection: string;
  is_private: boolean;
  created_at: string;
  updated_at: string;
}

export interface PersonalInsight {
  id: string;
  conversation_id: string | null;
  title: string;
  summary: string;
  themes: string[];
  created_at: string;
}

export interface BridgeSharedInfo {
  id: string;
  bridge_session_id: string;
  owner_user_id: string;
  owner_name: string;
  approved_summary: string;
  shared_needs: string[];
  shared_boundaries: string[];
  consent_granted_at: string;
}

export interface AgreementPoint {
  id: string;
  bridge_session_id: string;
  proposed_by_user_id: string | null;
  proposed_by_ai: boolean;
  text: string;
  status: "proposed" | "agreed" | "unresolved";
  creator_confirmed: boolean;
  partner_confirmed: boolean;
  created_at: string;
}

export interface BridgeSession {
  id: string;
  room_id: string;
  conversation_id: string;
  creator_id: string;
  creator_name: string;
  partner_id: string | null;
  partner_name: string;
  title: string;
  topic: string;
  mode: "connect" | "understand" | "resolve";
  status: string;
  common_ground_summary: string;
  common_ground_points: string[];
  creator_ready: boolean;
  partner_ready: boolean;
  outcome_summary: string;
  safety_frozen: boolean;
  invite_token?: string;
  shared_items: BridgeSharedInfo[];
  agreements: AgreementPoint[];
  created_at: string;
  updated_at: string;
}

export interface PrivatePerspective {
  id: string;
  bridge_session_id: string;
  user_id: string;
  raw_narrative: string;
  feelings_stated: string;
  core_needs: string;
  private_notes: Array<Record<string, any>>;
  ai_identified_concerns: string[];
  ai_neutral_reframe: string;
  ai_confidence: number;
  updated_at: string;
}

export interface BridgeInvitation {
  id: string;
  bridge_session_id: string;
  bridge_title: string;
  bridge_mode: string;
  bridge_topic: string;
  inviter_id: string;
  inviter_name: string;
  invitee_id: string | null;
  invitee_email: string;
  invite_token?: string;
  message: string;
  status: string;
  created_at: string;
  responded_at: string | null;
}

export interface AppNotification {
  id: string;
  kind: string;
  title: string;
  body: string;
  link_url: string;
  is_read: boolean;
  created_at: string;
}

export interface AIInterventionTrace {
  id: string;
  gate_route: string;
  decision_type: string;
  reason: string;
  possible_emotion: string;
  confidence: number;
  evidence: string;
  alternative_interpretation: string;
  recommended_action: string;
  provider_used: string;
  model_used: string;
  latency_ms: number;
  token_count: number;
  retry_count: number;
  validation_passed: boolean;
  selected_agents: string[];
  trace_json: Record<string, any>;
  created_at: string;
  executions: Array<{
    agent_name: string;
    stage: string;
    status: string;
    confidence: number;
    duration_ms: number;
  }>;
  agent_messages: Array<{
    from_agent: string;
    to_agent: string;
    message_type: string;
    payload_json: Record<string, any>;
  }>;
  tasks: Array<{
    assigned_agent: string;
    objective: string;
    status: string;
  }>;
}

export interface PersonalityFeatureFlags {
  personality_engine_enabled: boolean;
  observation_only: boolean;
  personalized_responses: boolean;
  adaptive_interventions: boolean;
  behavioral_updates_enabled: boolean;
  effective_mode: "disabled" | "observation_only" | "personalized" | "adaptive";
}

export interface PersonalityBaselineDim {
  key: string;
  score: number;
  low_letter: string;
  high_letter: string;
  low_label: string;
  high_label: string;
}

export interface PersonalityBehavioralItem {
  key: string;
  low_label: string;
  high_label: string;
  score: number;
  confidence: number;
  evidence_count: number;
  locked_by_user: boolean;
  updated_at: string | null;
}

export interface PersonalityHistoryItem {
  id: string;
  profile_version: number;
  dimension_level: string;
  dimension_key: string;
  old_score: number;
  new_score: number;
  delta: number;
  alpha: number;
  source: string;
  reason: string;
  created_at: string;
}

export interface PersonalityProfile {
  disclaimer: string;
  feature_flags: PersonalityFeatureFlags;
  consents: {
    personality_personalization: boolean;
    personality_behavioral_learning: boolean;
  };
  version: number;
  baseline: {
    source: string;
    confidence: number;
    type_label: string;
    assessment_completed_at: string | null;
    dimensions: PersonalityBaselineDim[];
  };
  declared_preferences: {
    depth?: "concise" | "balanced" | "detailed";
    tone?: "warm_empathetic" | "balanced" | "direct_analytical";
    structure?: "flexible" | "balanced" | "structured";
    reasoning?: "examples" | "balanced" | "conceptual";
  };
  personal_values: string[];
  decision_tendencies: Record<string, string>;
  inferred_behavioral_patterns: PersonalityBehavioralItem[];
  last_observation_at: string | null;
  history: PersonalityHistoryItem[];
}

export interface PersonalityAssessmentPayload {
  disclaimer: string;
  scale: Array<{ value: number; label: string }>;
  total_questions: number;
  questions: Array<{ id: string; dimension: string; text: string }>;
}

export interface PersonalityObservation {
  id: string;
  source: string;
  signal_key: string;
  evidence_value: number;
  confidence: number;
  alpha_applied: number;
  room_type: string;
  consent_snapshot: boolean;
  note: string;
  created_at: string;
}
