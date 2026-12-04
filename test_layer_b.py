import asyncio
from github_service import fetch_rules_from_github
from ai_engine import generate_and_verify_test_plan
from chroma_manager import chroma_manager

async def test_pipeline():
    print(" Step 1: Initializing local Vector Database...")
    chroma_manager.add_context(
        document_id="SFDC-4092", 
        text_content="Upgrade CPQ (Configure, Price, Quote) billing engine to support real-time multi-currency conversion for enterprise accounts.",
        metadata={"project": "Sales Cloud CPQ", "team": "Billing Architecture"}
    )
    print(" ChromaDB Ready.")
    
    print("\n Step 2: Fetching rulebook rules...")
    rules = await fetch_rules_from_github("https://example.com/dummy-url")
    print(" Rulebook loaded.")
    
    print("\n Step 3: Running local Actor-Critic Loop via Ollama...")
    
    
    jira_input = "Sales reps need to generate quotes in EUR and JPY, but the current CPQ engine only calculates in USD. Update the pricing calculator to fetch live exchange rates and update the Account Manager UI."
    
    
    mock_affected_services = ["CPQ_Pricing_Engine", "Currency_API", "Account_Manager"]
    
    final_output = generate_and_verify_test_plan(jira_input, mock_affected_services, rules)
    
    print("\n FINAL VERIFIED BLUEPRINT GENERATED FOR JIRA:\n")
    print(final_output)

if __name__ == "__main__":
    asyncio.run(test_pipeline())