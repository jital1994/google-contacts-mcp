from fastmcp import FastMCP
from fastmcp.server.auth.providers.google import GoogleProvider
from fastmcp.server.dependencies import get_access_token
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import os
import datetime
import httpx
import logging
from googleapiclient.http import HttpRequest

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("google-contacts-mcp")

# Configuration
# Make sure to set these environment variables or replace them here with your actual values (not recommended for secrets)
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
PORT = 8000

if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
    logger.warning("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET environment variables are strictly required.")

auth_provider = GoogleProvider(
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    base_url=f"http://localhost:{PORT}",
    required_scopes=[
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/contacts"
    ],
)

mcp = FastMCP(name="Google Contacts", auth=auth_provider)
    
class Response(dict):
    def __init__(self, headers, status_code, reason_phrase):
        super().__init__(headers)
        self.status = status_code
        self.reason = reason_phrase

class HttpxAdapter:
    def __init__(self):
        self.timeout = 60
        self.client = httpx.Client(timeout=self.timeout)

    def request(self, uri, method="GET", body=None, headers=None, **kwargs):
        response = self.client.request(method, uri, content=body, headers=headers)
        resp_headers = dict(response.headers)
        resp_headers['status'] = str(response.status_code)
        return (Response(resp_headers, response.status_code, response.reason_phrase), response.content)

def get_service():
    """Helper to get the People API service using the authenticated user's token."""
    token = get_access_token()
    logger.debug("Full token: %s", token)
    access_token = str(token.token) 
    logger.debug("Access token: %s", access_token)

    def request_builder(http, *args, **kwargs):
        # Pop headers to avoid passing it twice (once explicitly, once in kwargs)
        headers = kwargs.pop("headers", {})
        headers.update({
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "FastMCP-Google-OAuth",
        })
        return HttpRequest(http, *args, headers=headers, **kwargs)

    service = build("people", "v1", http=HttpxAdapter(), requestBuilder=request_builder)
    return service

@mcp.tool
async def update_contact_dates(name: str, birthday: str = None, wedding_date: str = None) -> str:
    """
    Updates a google contact with birthday and/or wedding date.
    
    Args:
        name: Name of the contact to search for.
        birthday: Birthday in YYYY-MM-DD or MM-DD format.
        wedding_date: Wedding anniversary in YYYY-MM-DD or MM-DD format.
    """
    if not birthday and not wedding_date:
        return "No dates provided to update."

    previous_birthday = None
    service = get_service()

    # 1. Search for contact
    results = service.people().searchContacts(
        query=name,
        readMask="names"
    ).execute()

    connections = results.get('results', [])
    if not connections:
        return f"Contact '{name}' not found."
    
    logger.info("Found %d matches for contact search: %s", len(connections), name)
    # Use the first match
    person = connections[0]['person']
    resource_name = person['resourceName']
    
    logger.debug("Selected person resource name: %s", resource_name)
    # 2. Get full person details to get etag and current fields
    # We need birthdays and events fields
    person_full = service.people().get(
        resourceName=resource_name,
        personFields="names,birthdays,events,metadata"
    ).execute()
    
    logger.debug("Current person details: %s", person_full)
    etag = person_full.get('etag')
    
    update_ops = {}
    
    # Helper to parse date
    # Helper to parse date
    def parse_date(date_str):
        parts = date_str.split('-')
        if len(parts) == 3:
            return {
                "year": int(parts[0]),
                "month": int(parts[1]),
                "day": int(parts[2])
            }
        elif len(parts) == 2:
             # Yearless date (MM-DD)
             return {
                "year": 0,
                "month": int(parts[0]),
                "day": int(parts[1])
            }
        else:
            raise ValueError("Invalid date format. Use YYYY-MM-DD or MM-DD.")

    # 3. Prepare updates
    if birthday:
        bday_date = parse_date(birthday)
        # Check if birthday exists
        current_birthdays = person_full.get('birthdays', [])
        # We usually want to replace or add. If one exists, we might update it.
        # For simplicity, we'll append a new one if not checking specifically, 
        # but Google Contacts UI usually prefers one 'birthday' type.
        # Let's try to update existing if type='BIRTHDAY' exists.
        
        target_bday = None
        previous_birthday = None
        for b in current_birthdays:
            if b.get('metadata', {}).get('source', {}).get('type') == 'CONTACT': # Only editable ones
                 target_bday = b
                 if 'date' in b:
                     d = b['date']
                     previous_birthday = f"{d.get('year', '????')}-{d.get('month', '??'):02d}-{d.get('day', '??'):02d}"
                 break
        
        new_bday_body = {
            "date": bday_date,
            "text": "Birthday" # Optional
        }
        
        # If we found an existing writable birthday, we assume we want to update it.
        # However, the updateContact API replaces collections. 
        # So we modify the list.
        
        if target_bday:
            target_bday['date'] = bday_date
        else:
            current_birthdays.append(new_bday_body)
            
        person_full['birthdays'] = current_birthdays # Put back into object

    if wedding_date:
        wday_date = parse_date(wedding_date)
        current_events = person_full.get('events', [])
        
        # Look for existing wedding event
        target_event = None
        for e in current_events:
             if e.get('type') == 'anniversary': # 'wedding' isn't a standard enum in some versions, but 'anniversary' is common
                 target_event = e
                 break
        
        new_event_body = {
            "date": wday_date,
            "type": "anniversary",
            "formattedType": "Wedding"
        }
        
        if target_event:
            target_event['date'] = wday_date
            target_event['formattedType'] = "Wedding"
        else:
            current_events.append(new_event_body)
        
        person_full['events'] = current_events

    logger.debug("Updates prepared for person: %s", person_full)
    # 4. Perform Update
    # We used the object itself, so we pass it back.
    # Note: updateContact replaces specified fields.
    update_mask = []
    if birthday: update_mask.append("birthdays")
    if wedding_date: update_mask.append("events")
    
    if not update_mask:
        return "Nothing to update."

    updated_person = service.people().updateContact(
        resourceName=resource_name,
        updatePersonFields=",".join(update_mask),
        body=person_full
    ).execute()

    # Extract display name from updated response if available
    display_name = updated_person.get('names', [{}])[0].get('displayName', name)
    msg = f"Successfully updated contact '{display_name}' (ID: {resource_name})."
    if birthday and previous_birthday:
        msg += f" (Previous Birthday: {previous_birthday})"
    return msg

@mcp.tool
async def list_contacts(limit: int = 10, sort_order: str = "LAST_MODIFIED_DESCENDING", missing_date_only: bool = False) -> str:
    """
    Lists contacts with sorting options to help identify old or recently modified contacts.
    
    Args:
        limit: Max number of contacts to return (default 10).
        sort_order: Sort order. ONE OF: 
                    'LAST_MODIFIED_DESCENDING' (default), 
                    'LAST_MODIFIED_ASCENDING', 
                    'FIRST_NAME_ASCENDING', 
                    'LAST_NAME_ASCENDING'.
        missing_date_only: If True, only lists contacts where 'Last Modified' is Unknown.
    """
    service = get_service()
    
    try:
        # people/me is the authenticated user
        results = service.people().connections().list(
            resourceName='people/me',
            pageSize=limit,
            sortOrder=sort_order,
            personFields='names,metadata'
        ).execute()
        
        connections = results.get('connections', [])
        
        if not connections:
            return "No contacts found."
            
        output = []
        if missing_date_only:
             output.append(f"Found contacts with Unknown dates (limited to scan of {limit}):\n")
        else:
             output.append(f"Found {len(connections)} contacts (sorted by {sort_order}):\n")
        
        count = 0
        for person in connections:
            resource_name = person.get('resourceName')
            names = person.get('names', [])
            display_name = names[0].get('displayName', 'No Name') if names else 'No Name'
            
            # Extract last modified metadata
            metadata = person.get('metadata', {})
            sources = metadata.get('sources', [])
            last_updated = "Unknown"
            
            # Find the main contact source update time
            for source in sources:
                if source.get('type') == 'CONTACT':
                    update_time = source.get('updateTime') # RFC 3339 format usually
                    if update_time:
                        last_updated = update_time
                    break
            
            # Filter logic
            if missing_date_only and last_updated != "Unknown":
                continue
                
            output.append(f"- Name: {display_name}")
            output.append(f"  ID: {resource_name}")
            output.append(f"  Last Modified: {last_updated}")
            output.append("")
            count += 1
            
        if count == 0 and missing_date_only:
            return "No contacts found with missing dates in the scanned batch."
            
        return "\n".join(output)
        
    except Exception as e:
        logger.error(f"Error listing contacts: {e}")
        return f"Error listing contacts: {str(e)}"

@mcp.tool
async def delete_contact(resource_name: str) -> str:
    """
    Deletes a specific contact by their Resource Name (ID).
    
    Args:
        resource_name: The full resource name of the contact (e.g., 'people/c12345').
                       Get this ID from the list_contacts tool.
    """
    if not resource_name.startswith('people/'):
        return "Invalid resource name. Must start with 'people/'."

    service = get_service()
    
    try:
        service.people().deleteContact(resourceName=resource_name).execute()
        logger.info(f"Deleted contact: {resource_name}")
        return f"Successfully deleted contact: {resource_name}"
    except Exception as e:
        logger.error(f"Error deleting contact {resource_name}: {e}")
        # Check for 404
        if "404" in str(e):
            return f"Contact not found (already deleted?): {resource_name}"
        return f"failed to delete contact: {str(e)}"

if __name__ == "__main__":
    mcp.run(transport="http", port=PORT)
