# Konect.US — Requirements Traceability Matrix & Known Limitations

## 1. Requirements Traceability Matrix

| Requirement | Implementation | Test Case | Status |
|---|---|---|---|
| **User Registration, Login, Logout & Token Revocation** | `backend/app/api/auth.py`, `core/security.py`, `AuthPage.tsx` | `test_scenario_1_auth_profile_preferences_logout_reset_delete` | Fully implemented |
| **Email Verification & Password Reset** | `AuthToken` model, `/api/auth/verify-email`, `/forgot-password`, `/reset-password` | `test_scenario_1_auth_profile_preferences_logout_reset_delete` | Fully implemented (SMTP optional; dev token preview in dev mode) |
| **Profiles, Preferences, Consents & Account Deletion** | `api/users.py`, `Profile`, `UserPreference`, `ConsentRecord`, `OnboardingPage.tsx`, `SettingsPage.tsx` | `test_scenario_1_auth_profile_preferences_logout_reset_delete` | Fully implemented |
| **Inner Sanctuary Private AI Chat & Persistence** | `api/sanctuary.py`, `SanctuaryPage.tsx`, `Conversation(kind='sanctuary')` | `test_scenario_2_inner_sanctuary_private_ai_and_persistence` | Fully implemented |
| **Emotional Check-Ins, Journals & Personal Insights** | `EmotionalCheckIn`, `JournalEntry`, `PersonalInsight`, `SanctuaryPage.tsx` | `test_scenario_2_inner_sanctuary_private_ai_and_persistence` | Fully implemented |
| **The Bridge 13-Step Workflow & 3 Modes (`Connect`/`Understand`/`Resolve`)** | `api/bridge.py`, `BridgePage.tsx`, `BridgeSession`, `Invitation` | `test_scenario_3_and_5_bridge_mediation_privacy_and_silence` | Fully implemented |
| **Isolated Private Perspective Spaces & Consent Gate** | `PrivatePerspective`, `SharedApprovedInfo`, `api/bridge.py` (`?user_id` guard) | `test_scenario_3_and_5_bridge_mediation_privacy_and_silence` | Fully implemented |
| **Common Ground & Dual-Confirmed Agreements** | `discover_common_ground`, `AgreementPoint`, `BridgePage.tsx` | `test_scenario_3_and_5_bridge_mediation_privacy_and_silence` | Fully implemented |
| **AI Harmony Stages 0–9 (LangGraph + 6 Specialized Agents)** | `backend/app/ai_harmony/` (`gate.py`, `context.py`, `agents.py`, `validator.py`, `graph.py`) | Scenarios 2, 3, 4, 6 | Fully implemented |
| **Deliberate Silence Decision (`SILENCE` / `WAIT`)** | `gate.py`, `PlanningAgent`, `ChatWorkspace.tsx` silence banner | `test_scenario_3_and_5_bridge_mediation_privacy_and_silence` | Fully implemented |
| **Stage 6 Validation, Retry, Privacy Leak Guard & Fallback** | `validator.py`, `graph.py` conditional retry loop | `test_scenario_4_ai_failure_validation_retry_and_fallback` | Fully implemented |
| **Human Escalation, Safety Freeze & Support Resources** | `gate.py`, `SafetyAgent`, `api/safety.py`, `SafetySupportPage.tsx` | `test_scenario_6_safety_escalation_non_bypassable` | Fully implemented |
| **Real-Time Messaging (WS, Typing, Presence, Reactions, Edits, Read Receipts)** | `core/websocket.py`, `api/ws.py`, `api/messaging.py`, `ChatWorkspace.tsx` | `test_scenario_7_realtime_messaging_reactions_edits_and_websocket` | Fully implemented |
| **LLM Provider Abstraction (Ollama / OpenAI / Gemini / Anthropic / Fallback)** | `ai_harmony/providers.py`, `/api/harmony/provider-status` | Verified via `local_fallback` + mocked LLM failure tests | Fully implemented (live external keys tested when supplied) |
| **Database Migrations (Alembic) & Seed Data** | `backend/alembic/versions/1bd0ad816271_initial_schema.py`, `seed.py` | Applied via `alembic upgrade head` | Fully implemented |

---

## 2. Known Limitations & Future Improvements
1. **Local Structured NLP Fallback vs. External LLM**: In environments without an external API key (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) or a running Ollama model, `ProviderRouter` transparently drops to `local_fallback` (`konect-structured-nlp-v1`). Connecting a real model immediately unlocks richer open-ended reasoning with zero code changes.
2. **Semantic Vector Memory (`pgvector`)**: Bounded recent-message & summary retrieval is used for MVP simplicity; adding `pgvector` embeddings for long-horizon consented shared history is a clean drop-in upgrade to `ResearchAgent`.
3. **Single-Process WebSocket Hub**: In-process `ConnectionManager` handles WebSockets cleanly without Redis; multi-worker horizontal scaling would add Redis Pub/Sub behind `ConnectionManager`.
4. **Avatar Binary Upload**: Profiles currently support avatar accent colors and `avatar_url`; adding S3/local file upload for custom image binaries can be added on top of `Profile.avatar_url`.
5. **Inherent Limits from Proposal Section 8**: AI Harmony cannot know internal unstated feelings with certainty, adjudicate truth in disputed personal histories, guarantee neutrality across every dialect, or force unwilling participants to reconcile.
