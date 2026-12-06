from typing import Optional, List
import os
from pydantic import BaseModel, Field

class JiraWebhookPayload(BaseModel):
    ticket_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: Optional[str] = None
    priority: str = Field(default="Medium", min_length=1)
    
class AlertWebhookPayload(BaseModel):
    alert_id: str = Field(..., min_length=1)
    service: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)

class GitHubWebhookPayload(BaseModel):
    pr_id: str = Field(..., min_length=1)
    ticket_id: str = Field(..., min_length=1)
    commit_id: str = Field(..., min_length=1)
    raw_diff: str = Field(..., min_length=1)
    service: Optional[str] = None

class DeploymentWebhookPayload(BaseModel):
    deployment_id: str=Field(..., min_length=1)
    pr_id: str=Field(..., min_length=1)
    service: str=Field(..., min_length=1)
    environment: str=Field(..., min_length=1)
    status: str = "success"
    deployed_at: Optional[str] = None

class DatadogWebhookPayload(BaseModel):
    alert_id: str = Field(min_length=1)
    status: str = Field(min_length=1)
    title: Optional[str] = None
    message: Optional[str] = None
    severity: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    service: Optional[str] = None
    occurred_at: Optional[str] = None
    environment: Optional[str] = None
    model_config={"extra":"ignore"}

class NormalizedAlert(BaseModel):
    alert_id: str 
    service: str
    error_msg: str
    status: str
    severity: Optional[str] = None
    source: str                      



def normalize_datadog(payload: DatadogWebhookPayload) -> NormalizedAlert:
    """
    Translates the raw Datadog payload into the NormalizedAlert format
    that the BlastTrace Graph Manager expects.
    """
    
    alert_message = payload.title or payload.message or "Critical Datadog Incident Detected"
    
    tagged_services = {tag.split(":",1)[1].strip() for tag in payload.tags if tag.startswith("service:") and tag.split(":",1)[1].strip()}
    service = (payload.service or "").strip() or (next(iter(tagged_services)) if len(tagged_services)==1 else "") or os.getenv("BLASTTRACE_DEFAULT_SERVICE", "").strip()
    return NormalizedAlert(
        alert_id=payload.alert_id,
        service=service,   
        error_msg=alert_message,
        status=payload.status,
        severity=payload.severity,
        source="datadog"
    )