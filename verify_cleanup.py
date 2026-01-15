from fastmcp import Client
import asyncio

async def main():
    async with Client("http://localhost:8000/mcp", auth="oauth") as client:
        print("✓ Connected to MCP server")
        
        # Test 1: List contacts sorted by Last Modified (Descending)
        print("\n--- Testing list_contacts (Last Modified Descending) ---")
        try:
            result = await client.call_tool("list_contacts", arguments={
                "limit": 5,
                "sort_order": "LAST_MODIFIED_DESCENDING"
            })
            print(result)
        except Exception as e:
            print(f"Error: {e}")

        # Test 2: List contacts sorted by First Name
        print("\n--- Testing list_contacts (First Name Ascending) ---")
        try:
            result = await client.call_tool("list_contacts", arguments={
                "limit": 3,
                "sort_order": "FIRST_NAME_ASCENDING"
            })
            print(result)
        except Exception as e:
            print(f"Error: {e}")

        # Test 3: List contacts with missing/unknown dates
        print("\n--- Testing list_contacts (Missing Dates Only) ---")
        try:
            result = await client.call_tool("list_contacts", arguments={
                "limit": 10,
                "sort_order": "LAST_MODIFIED_DESCENDING",
                "missing_date_only": True
            })
            print(result)
        except Exception as e:
            print(f"Error: {e}")

        # Test 4: Update contact with MM-DD format (Yearless)
        print("\n--- Testing update_contact_dates (MM-DD format) ---")
        # Note: You'll need a valid contact name here for this to actually work
        test_contact_name = "Test Contact" 
        try:
            print(f"Attempting to update birthday for '{test_contact_name}' to 12-25 (no year)...")
            # We wrap in try specific to tool call to show result or specific error
            result = await client.call_tool("update_contact_dates", arguments={
                "name": test_contact_name,
                "birthday": "12-25" 
            })
            print(result)
        except Exception as e:
            print(f"Error (expected if contact not found): {e}")

if __name__ == "__main__":
    asyncio.run(main())
