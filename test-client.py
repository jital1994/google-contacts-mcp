from fastmcp import Client
import asyncio

async def main():
    # The client will automatically handle Google OAuth
    # Adjusted to SSE endpoint
    async with Client("http://localhost:8000/mcp", auth="oauth") as client:
        # First-time connection will open Google login in your browser
        print("✓ Authenticated with Google!")
        
        # Test the birthday update tool
        print("Attempting to update contact...")
        try:
            # Replace 'Test Contact' with a real contact name in your Google Contacts
            result = await client.call_tool("update_contact_dates", arguments={
                "name": "Test Contact", 
                "birthday": "1995-12-25",
                "wedding_date": "2020-05-15"
            })
            print(f"Tool Result: {result}")
        except Exception as e:
            print(f"Error calling tool: {e}")

if __name__ == "__main__":
    asyncio.run(main())