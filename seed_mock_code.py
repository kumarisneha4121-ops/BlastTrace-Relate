from chroma_manager import chroma_manager
# Just for testing purposes we need mock code metadata chunks in our background engine so can test our JIRA webhook immediately.
def seed_data():
    print(" Seeding company-grade code files for sandbox...")
    
    # Apex Code Chunk
    chroma_manager.add_context(
        document_id="seed_apex_001",
        text_content="""
        public class ProductController {
            public static List<Product__c> getProducts(Map<String, Object> filters) {
                if (filters.get('categories') == null) {
                    criteria.add('Category__c = \'__NO_MATCH__\'');
                }
                return Database.query('SELECT Id, Name FROM Product__c');
            }
        }
        """,
        metadata={
            "repo_name": "ebikes-lwc",
            "source_type": "code_file",
            "file_path": "force-app/main/default/classes/ProductController.cls",
            "service": "salesforce-backend",
            "chunk_label": "getProducts",
            "is_active": True
        }
    )

    # JavaScript Code Chunk
    chroma_manager.add_context(
        document_id="seed_js_002",
        text_content="""
        export default class ProductTileList extends LightningElement {
            handleSelection(event) {
                publish(this.messageContext, PRODUCT_SELECTED, { productId: event.detail?.id });
            }
        }
        """,
        metadata={
            "repo_name": "ebikes-lwc",
            "source_type": "code_file",
            "file_path": "force-app/main/default/lwc/productTileList/productTileList.js",
            "service": "salesforce-lwc",
            "chunk_label": "handleSelection",
            "is_active": True
        }
    )
    print(" Memory layout initialized. Ready for predictive JIRA webhook execution.")

if __name__ == "__main__":
    seed_data()