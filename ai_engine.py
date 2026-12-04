from llm_client import generate_text

def generate_and_verify_test_plan(jira_text: str, affected_services: list, rulebook_text: str) -> str:
    services_str = ", ".join(affected_services)
    
    actor_prompt = f"""
    You are the BlastTrace Lead QA Architect. 
    Analyze this JIRA Requirement: "{jira_text}"
    The core infrastructure engine determined that these services are affected: [{services_str}].
    
    Based on these company guidelines:
    {rulebook_text}
    
    Generate an impact blueprint detailing:
    1. Affected Services
    2. Impacted APIs
    3. Required Test Scenarios
    
    Keep the output clean and structured using markdown text only. Do not write code blocks.
    """
    
    actor_response = generate_text(actor_prompt)
    raw_plan = actor_response
    
    
    critic_prompt = f"""
    You are the BlastTrace Security & Policy Auditor.
    Review this draft test blueprint:
    ---
    {raw_plan}
    ---
    
    Cross-reference it with the explicit guidelines found in the company rulebook:
    {rulebook_text}
    
    Verify that all service boundaries are correct and that the required test names match company safety criteria. 
    If there are errors, correct them. Output the finalized, approved markdown format text exactly.
    """
    
    critic_response = generate_text(critic_prompt)
    final_verified_plan = critic_response
    
    return final_verified_plan