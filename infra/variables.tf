variable "project_id" {
  description = "The Google Cloud project that hosts agentdesk."
  type        = string
}

variable "region" {
  description = "Close to the Supabase project (eu-west-1, Ireland)."
  type        = string
  default     = "europe-west1"
}

variable "core_image" {
  description = "Image for the API and the worker, e.g. europe-west1-docker.pkg.dev/<p>/agentdesk/core:<sha>. Empty until the first build."
  type        = string
  default     = ""
}

variable "dashboard_image" {
  description = "Image for the dashboard. Empty until the first build."
  type        = string
  default     = ""
}

variable "langfuse_host" {
  type    = string
  default = "https://langfuse.senalab.dev"
}

variable "langfuse_project_id" {
  type    = string
  default = "cmuzbb1t2000gp708h15hk9ns"
}

variable "telegram_chat_id" {
  type    = string
  default = "232114558"
}

variable "mistral_model" {
  type    = string
  default = "ministral-8b-latest"
}

variable "model_chain" {
  description = "Providers in order; one without a key secret is skipped."
  type        = string
  default     = "mistral,anthropic,offline"
}

variable "with_anthropic" {
  description = "Set true once the anthropic-api-key secret has a value (Cloud Run refuses a secret with no version)."
  type        = bool
  default     = false
}

variable "shop_intake_url" {
  description = "n8n webhook the demo store's chat posts to; empty sends straight to the API."
  type        = string
  default     = "https://n8n.senalab.dev/webhook/agentdesk/intake"
}

variable "with_voice" {
  description = "Set true once elevenlabs-api-key and voice-tool-secret have values."
  type        = bool
  default     = false
}

variable "with_voice_webhook" {
  description = "Set true once elevenlabs-webhook-secret has a value (from ElevenLabs' webhook settings)."
  type        = bool
  default     = false
}

variable "elevenlabs_agent_id" {
  description = "The voice agent created by `agentdesk voice-setup`; empty keeps phone support off."
  type        = string
  default     = ""
}

variable "with_traffic" {
  description = "Simulated customers write in every 15 minutes (about 100 tickets a day). Needs a paid model key: on Mistral's free tier (2 requests a minute) most tickets would fall back to the offline model."
  type        = bool
  default     = false
}

variable "demo_tickets_per_day" {
  description = "Visitor messages accepted per 24 hours across every entry point; 0 = no cap."
  type        = number
  default     = 200
}

variable "demo_calls_per_day" {
  description = "Phone calls the store may start per 24 hours; 0 = no cap."
  type        = number
  default     = 20
}

variable "dashboard_domain" {
  description = "Custom hostname for the dashboard (CNAME to ghs.googlehosted.com); empty for none."
  type        = string
  default     = "agentdesk.senalab.dev"
}
