from fastapi import FastAPI, APIRouter
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from typing import List
import uuid
from datetime import datetime, timezone


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


# Define Models
class StatusCheck(BaseModel):
    model_config = ConfigDict(extra="ignore")  # Ignore MongoDB's _id field
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_name: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class StatusCheckCreate(BaseModel):
    client_name: str

class ContactForm(BaseModel):
    model_config = ConfigDict(extra="ignore")
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    email: str
    phone: str
    businessType: str = ""
    message: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class ContactFormCreate(BaseModel):
    name: str
    email: str
    phone: str
    businessType: str = ""
    message: str = ""

# Add your routes to the router instead of directly to app
@api_router.get("/")
async def root():
    return {"message": "Hello World"}

@api_router.post("/status", response_model=StatusCheck)
async def create_status_check(input: StatusCheckCreate):
    status_dict = input.model_dump()
    status_obj = StatusCheck(**status_dict)
    
    # Convert to dict and serialize datetime to ISO string for MongoDB
    doc = status_obj.model_dump()
    doc['timestamp'] = doc['timestamp'].isoformat()
    
    _ = await db.status_checks.insert_one(doc)
    return status_obj

@api_router.get("/status", response_model=List[StatusCheck])
async def get_status_checks():
    # Exclude MongoDB's _id field from the query results
    status_checks = await db.status_checks.find({}, {"_id": 0}).to_list(1000)
    
    # Convert ISO string timestamps back to datetime objects
    for check in status_checks:
        if isinstance(check['timestamp'], str):
            check['timestamp'] = datetime.fromisoformat(check['timestamp'])
    
    return status_checks

@api_router.post("/contact", response_model=ContactForm)
async def create_contact(input: ContactFormCreate):
    """Handle contact form submissions and send email notification"""
    contact_dict = input.model_dump()
    contact_obj = ContactForm(**contact_dict)
    
    # Convert to dict and serialize datetime to ISO string for MongoDB
    doc = contact_obj.model_dump()
    doc['timestamp'] = doc['timestamp'].isoformat()
    
    # Save to database
    await db.contacts.insert_one(doc)
    
    # Send email notification
    try:
        send_contact_email(contact_obj)
        logger.info(f"Contact form submitted by {contact_obj.name} ({contact_obj.email})")
    except Exception as e:
        logger.error(f"Failed to send email notification: {str(e)}")
    
    return contact_obj

def send_contact_email(contact: ContactForm):
    """Send email notification for new contact form submission"""
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    
    recipient = "sagargohil@proton.me"
    
    # Create email message
    msg = MIMEMultipart('alternative')
    msg['Subject'] = f"New Contact Form Submission - {contact.name}"
    msg['From'] = "noreply@clubxero.com"
    msg['To'] = recipient
    
    # Create HTML email content
    html_content = f"""
    <html>
      <body style="font-family: system-ui, sans-serif; color: #0e0f0c; padding: 20px;">
        <div style="max-width: 600px; margin: 0 auto; background: #F5F5F1; border-radius: 12px; padding: 30px;">
          <h2 style="color: #218091; margin-bottom: 20px;">New Contact Form Submission</h2>
          
          <div style="background: white; border-radius: 8px; padding: 20px; margin-bottom: 15px;">
            <p style="margin: 5px 0;"><strong>Name:</strong> {contact.name}</p>
            <p style="margin: 5px 0;"><strong>Email:</strong> <a href="mailto:{contact.email}" style="color: #218091;">{contact.email}</a></p>
            <p style="margin: 5px 0;"><strong>Phone:</strong> <a href="tel:{contact.phone}" style="color: #218091;">{contact.phone}</a></p>
            {"<p style='margin: 5px 0;'><strong>Business Type:</strong> " + contact.businessType + "</p>" if contact.businessType else ""}
          </div>
          
          {"<div style='background: white; border-radius: 8px; padding: 20px;'><p style='margin: 5px 0;'><strong>Message:</strong></p><p style='margin: 10px 0; line-height: 1.6;'>" + contact.message + "</p></div>" if contact.message else ""}
          
          <p style="margin-top: 20px; font-size: 14px; color: #83928c;">
            Submitted on: {contact.timestamp.strftime('%B %d, %Y at %I:%M %p')}
          </p>
        </div>
      </body>
    </html>
    """
    
    # Attach HTML content
    html_part = MIMEText(html_content, 'html')
    msg.attach(html_part)
    
    # For now, just log the email content (email sending requires SMTP configuration)
    logger.info(f"Email notification prepared for {recipient}")
    logger.info(f"Contact details: {contact.name} - {contact.email} - {contact.phone}")
    
    # Note: Actual email sending requires SMTP server configuration
    # This can be configured later with services like SendGrid, AWS SES, etc.

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()