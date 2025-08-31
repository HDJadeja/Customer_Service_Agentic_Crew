import os
import sqlite3
from datetime import datetime
from crewai import Agent, Task, Crew, Process
from crewai.tools import tool
from typing import Optional
import litellm
from dotenv import load_dotenv

litellm.drop_params = True
load_dotenv()
API_KEY = os.getenv("API_KEY")
 
for key in list(os.environ.keys()):
    if 'OPENAI' in key.upper():
        os.environ.pop(key, None)

os.environ["GOOGLE_API_KEY"] = API_KEY
os.environ["LITELLM_MODEL"] = "gemini/gemini-2.0-flash"
os.environ["LLM_MODEL"] = "gemini/gemini-2.0-flash"
os.environ["LLM_API_KEY"] = API_KEY

from crewai.llm import LLM

def setup_database():
    conn = sqlite3.connect('restaurant.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tables (
            table_id INTEGER PRIMARY KEY,
            capacity INTEGER NOT NULL,
            status TEXT DEFAULT 'available',
            location TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bookings (
            booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            customer_phone TEXT,
            table_id INTEGER,
            date_time TEXT NOT NULL,
            party_size INTEGER NOT NULL,
            status TEXT DEFAULT 'confirmed',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (table_id) REFERENCES tables (table_id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS complaints (
            complaint_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            customer_phone TEXT,
            complaint_text TEXT NOT NULL,
            category TEXT,
            status TEXT DEFAULT 'received',
            priority TEXT DEFAULT 'medium',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            resolved_at TEXT
        )
    ''')
    
    cursor.execute('SELECT COUNT(*) FROM tables')
    if cursor.fetchone()[0] == 0:
        tables_data = [
            (1, 2, 'available', 'window'),
            (2, 4, 'available', 'center'),
            (3, 6, 'available', 'patio'),
            (4, 2, 'available', 'booth'),
            (5, 8, 'available', 'private'),
            (6, 4, 'available', 'bar'),
            (7, 4, 'available', 'corner'),
            (8, 6, 'available', 'main'),
            (9, 6, 'available', 'side'),
        ]
        cursor.executemany('INSERT INTO tables VALUES (?, ?, ?, ?)', tables_data)
    
    conn.commit()
    conn.close()

@tool("Find available tables")
def find_tables(date: str, time: str, party_size: int) -> str:
    """
    Find available tables for specified date, time and party size.
    Args:
        date: Date in YYYY-MM-DD format
        time: Time in HH:MM format  
        party_size: Number of people
    """

    if not date or not time or not party_size:
        return "ERROR: Missing required information. Need date (YYYY-MM-DD), time (HH:MM), and party size."
    
    try:
        
        datetime.strptime(date, '%Y-%m-%d')
        datetime.strptime(time, '%H:%M')
    except ValueError:
        return "ERROR: Invalid date/time format. Use YYYY-MM-DD for date and HH:MM for time."
    
    if party_size < 1 or party_size > 20:
        return "ERROR: Party size must be between 1 and 20 people."
    
    try:
        booking_time = f"{date} {time}"
        
        conn = sqlite3.connect('restaurant.db')
        cursor = conn.cursor()
        
       
        cursor.execute('''
            SELECT t.table_id, t.capacity, t.location
            FROM tables t
            WHERE t.table_id NOT IN (
                SELECT table_id FROM bookings 
                WHERE date_time = ? AND status = 'confirmed'
            )
            ORDER BY t.capacity ASC
        ''', (booking_time,))
        
        all_available = cursor.fetchall()
        
       
        large_enough = [table for table in all_available if table[1] >= party_size]
        
      
        cursor.execute('''
            SELECT table_id, customer_name, party_size 
            FROM bookings 
            WHERE date_time = ? AND status = 'confirmed'
        ''', (booking_time,))
        
        booked_tables = cursor.fetchall()
        conn.close()
        
        result = f"Tables for {party_size} people on {date} at {time}:\n\n"
        
        if large_enough:
            result += "SINGLE TABLE OPTIONS:\n"
            for table in large_enough:
                result += f"• Table {table[0]}: {table[1]} seats ({table[2]} area)\n"
        
        
        if not large_enough or party_size >= 8:
            result += "\nMULTIPLE TABLE OPTIONS (for splitting your group):\n"
            
            
            if party_size >= 10:
                
                result += "Available tables for splitting:\n"
                for table in all_available:
                    result += f"• Table {table[0]}: {table[1]} seats ({table[2]} area)\n"
                
                total_seats = sum(table[1] for table in all_available)
                result += f"\nTotal available seats: {total_seats}"
                if total_seats >= party_size:
                    result += " (enough for your group)"
                else:
                    result += " (not enough - try a different time)"
            
            else:
               
                best_combos = []
                
                
                for i, table1 in enumerate(all_available):
                    for table2 in all_available[i+1:]:
                        if table1[1] + table2[1] >= party_size:
                            combo_seats = table1[1] + table2[1]
                            best_combos.append((combo_seats, f"Tables {table1[0]} + {table2[0]}: {combo_seats} total seats"))
                
                
                best_combos.sort(key=lambda x: x[0])
                
                if best_combos:
                    result += "Suggested combinations:\n"
                    for _, combo_desc in best_combos[:3]: 
                        result += f"• {combo_desc}\n"
        
        
        if booked_tables:
            result += f"\nCurrently booked at {time}:\n"
            for booking in booked_tables:
                result += f"• Table {booking[0]}: {booking[1]} ({booking[2]} people)\n"
        
        if not all_available:
            result = f"Sorry, all tables are booked for {date} at {time}. Try a different time."
        
        return result
            
    except Exception as e:
        return f"Unable to check availability: {str(e)}"

@tool("Check database state")
def check_database_state(table_id: int, date: str, time: str) -> str:
    """
    Debug tool to check what's in the database for a specific table/time.
    Args:
        table_id: Table ID to check
        date: Date in YYYY-MM-DD format
        time: Time in HH:MM format
    """
    try:
        booking_time = f"{date} {time}"
        conn = sqlite3.connect('restaurant.db')
        cursor = conn.cursor()
        
       
        cursor.execute('''
            SELECT booking_id, customer_name, customer_phone, date_time, party_size, status, created_at
            FROM bookings 
            WHERE table_id = ? AND date_time = ?
        ''', (table_id, booking_time))
        
        bookings = cursor.fetchall()
        
        result = f"DEBUG: Table {table_id} at {booking_time}:\n"
        if bookings:
            for booking in bookings:
                result += f"  Booking #{booking[0]}: {booking[1]} ({booking[2]}) - {booking[5]} status - Created: {booking[6]}\n"
        else:
            result += "  No bookings found for this table/time\n"
        
        
        cursor.execute('SELECT capacity, location FROM tables WHERE table_id = ?', (table_id,))
        table_info = cursor.fetchone()
        if table_info:
            result += f"  Table capacity: {table_info[0]} seats, Location: {table_info[1]}\n"
        else:
            result += "  ERROR: Table does not exist!\n"
        
        conn.close()
        return result
        
    except Exception as e:
        return f"Debug check failed: {str(e)}"

@tool("Make reservation")
def make_reservation(name: str, phone: str, table_id: int, date: str, time: str, party_size: int) -> str:
    """
    Book a table with customer information.
    Args:
        name: Customer name
        phone: Customer phone number
        table_id: Table ID to book
        date: Date in YYYY-MM-DD format
        time: Time in HH:MM format
        party_size: Number of people
    """
   
    if not name or name.lower() in ["unknown", "", "none", "null"]:
        return "ERROR: CANNOT BOOK - Customer name is required. Ask the customer for their name first."
    
    if not phone or phone.lower() in ["unknown", "", "none", "null"]:
        return "ERROR: CANNOT BOOK - Customer phone number is required. Ask the customer for their phone number first."
    
    if not table_id or table_id <= 0:
        return "ERROR: CANNOT BOOK - Valid table ID required. Use 'Find available tables' tool first."
    
    if not date or not time:
        return "ERROR: CANNOT BOOK - Date and time are required."
    
    if not party_size or party_size < 1:
        return "ERROR: CANNOT BOOK - Valid party size required."
    
    
    try:
        datetime.strptime(date, '%Y-%m-%d')
        datetime.strptime(time, '%H:%M')
    except ValueError:
        return "ERROR: CANNOT BOOK - Invalid date/time format. Use YYYY-MM-DD and HH:MM."
    
    try:
        booking_time = f"{date} {time}"
        
        conn = sqlite3.connect('restaurant.db')
        cursor = conn.cursor()
        
        
        conn.execute('BEGIN TRANSACTION')
        
       
        cursor.execute('''
            SELECT booking_id, customer_name, status, created_at
            FROM bookings 
            WHERE table_id = ? AND date_time = ?
        ''', (table_id, booking_time))
        
        existing_bookings = cursor.fetchall()
        debug_info = f"DEBUG: Found {len(existing_bookings)} existing bookings for Table {table_id} at {booking_time}"
        
    
        cursor.execute('SELECT capacity FROM tables WHERE table_id = ?', (table_id,))
        table_info = cursor.fetchone()
        
        if not table_info:
            conn.rollback()
            conn.close()
            return f"ERROR: Table {table_id} does not exist. Please check available tables first."
        
        if table_info[0] < party_size:
            conn.rollback()
            conn.close()
            return f"ERROR: Table {table_id} only seats {table_info[0]} people, but you need {party_size} seats."
        
    
        cursor.execute('''
            SELECT COUNT(*) FROM bookings 
            WHERE table_id = ? AND date_time = ? AND status = 'confirmed'
        ''', (table_id, booking_time))
        
        confirmed_count = cursor.fetchone()[0]
        
        if confirmed_count > 0:
            conn.rollback()
            conn.close()
           
            return f"BOOKING FAILED: Table {table_id} has {confirmed_count} confirmed booking(s) for {booking_time}.\n{debug_info}\nPlease choose a different table or time."
        
       
        cursor.execute('''
            INSERT INTO bookings (customer_name, customer_phone, table_id, date_time, party_size)
            VALUES (?, ?, ?, ?, ?)
        ''', (name, phone, table_id, booking_time, party_size))
        
        booking_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        return f"RESERVATION CONFIRMED!\n\nBooking #{booking_id}\nCustomer: {name}\nPhone: {phone}\nTable {table_id} on {date} at {time}\nParty size: {party_size} people\n\nPlease arrive 15 minutes early. Thank you!"
        
    except Exception as e:
        return f"BOOKING SYSTEM ERROR: {str(e)} - Please try again or call (555) 123-4567."

@tool("Cancel reservation")
def cancel_reservation(booking_id: Optional[int] = None, name: Optional[str] = None, phone: Optional[str] = None) -> str:
    """
    Cancel a table booking using booking ID or customer details.
    Args:
        booking_id: Booking ID if known
        name: Customer name
        phone: Customer phone number
    """
    if not booking_id and (not name or not phone):
        return "ERROR: Need either booking ID OR both customer name and phone number to cancel."
    
    try:
        conn = sqlite3.connect('restaurant.db')
        cursor = conn.cursor()
        
        conn.execute('BEGIN TRANSACTION')
        
        if booking_id:
            cursor.execute('''
                SELECT customer_name, table_id, date_time FROM bookings
                WHERE booking_id = ? AND status = 'confirmed'
            ''', (booking_id,))
            booking_info = cursor.fetchone()
            
            if not booking_info:
                conn.rollback()
                conn.close()
                return f"No active reservation found with booking ID #{booking_id}."
            
            cursor.execute('''
                UPDATE bookings SET status = 'cancelled' 
                WHERE booking_id = ? AND status = 'confirmed'
            ''', (booking_id,))
            
            result = f"Reservation #{booking_id} for {booking_info[0]} has been cancelled.\nTable {booking_info[1]} at {booking_info[2]} is now available."
            
        else:
            cursor.execute('''
                SELECT booking_id, table_id, date_time FROM bookings
                WHERE customer_name = ? AND customer_phone = ? AND status = 'confirmed'
                ORDER BY created_at DESC LIMIT 1
            ''', (name, phone))
            booking_info = cursor.fetchone()
            
            if not booking_info:
                conn.rollback()
                conn.close()
                return f"No active reservation found for {name} with phone {phone}."
            
            cursor.execute('''
                UPDATE bookings SET status = 'cancelled'
                WHERE customer_name = ? AND customer_phone = ? AND status = 'confirmed'
            ''', (name, phone))
            
            result = f"Reservation #{booking_info[0]} for {name} has been cancelled.\nTable {booking_info[1]} at {booking_info[2]} is now available."
        
        conn.commit()
        conn.close()
        return result
            
    except Exception as e:
        return f"CANCELLATION ERROR: {str(e)} - Please call (555) 123-4567 for help."

@tool("Look up customer history")
def customer_history(name: str, phone: Optional[str] = None) -> str:
    """
    Check customer's booking history to help with complaints.
    Args:
        name: Customer name
        phone: Customer phone number (optional)
    """
    if not name or name.lower() in ["unknown", "", "none"]:
        return "ERROR: Customer name is required to look up history. Ask the customer for their name first."
    
    try:
        conn = sqlite3.connect('restaurant.db')
        cursor = conn.cursor()
        
        if phone and phone.lower() not in ["unknown", "", "none"]:
            cursor.execute('''
                SELECT booking_id, table_id, date_time, party_size, status
                FROM bookings 
                WHERE customer_name = ? AND customer_phone = ?
                ORDER BY created_at DESC LIMIT 5
            ''', (name, phone))
        else:
            cursor.execute('''
                SELECT booking_id, table_id, date_time, party_size, status
                FROM bookings 
                WHERE customer_name = ?
                ORDER BY created_at DESC LIMIT 5
            ''', (name,))
        
        history = cursor.fetchall()
        conn.close()
        
        if history:
            result = f"Recent visits for {name}:\n"
            for visit in history:
                result += f"• Booking #{visit[0]}: Table {visit[1]} on {visit[2]} for {visit[3]} people ({visit[4]})\n"
            return result
        else:
            return f"No previous visits found for {name}."
            
    except Exception as e:
        return f"Cannot access customer history: {str(e)}"

@tool("Record complaint")
def record_complaint(name: str, phone: str, complaint: str, category: str = "general") -> str:
    """
    Log a customer complaint in the database.
    Args:
        name: Customer name
        phone: Customer phone number
        complaint: Complaint description
        category: Complaint category (food, service, cleanliness, billing, etc.)
    """
   
    if not name or name.lower() in ["unknown", "", "none", "null"]:
        return "ERROR: CANNOT LOG COMPLAINT - Customer name is required. Ask: 'Could you please tell me your name?'"
    
    if not phone or phone.lower() in ["unknown", "", "none", "null"]:
        return "ERROR: CANNOT LOG COMPLAINT - Customer phone number is required. Ask: 'What's the best phone number to reach you at?'"
    
    if (not complaint or 
        complaint.lower() in ["unknown", "", "none", "no details provided", "not specified", "general complaint"] or
        len(complaint.strip()) < 10):
        return "ERROR: CANNOT LOG COMPLAINT - Need actual complaint details. Ask: 'Could you tell me specifically what happened during your visit? What went wrong?'"
    
    try:
        conn = sqlite3.connect('restaurant.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO complaints (customer_name, customer_phone, complaint_text, category)
            VALUES (?, ?, ?, ?)
        ''', (name, phone, complaint, category))
        
        complaint_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        return f"Complaint recorded as case #{complaint_id}.\n\nWe'll contact you at {phone} within 24 hours to resolve this issue, {name}.\n\nThank you for bringing this to our attention."
        
    except Exception as e:
        return f"Failed to record complaint: {str(e)}"

class RestaurantStaff:
    
    def __init__(self):
        self.llm = LLM(
            model="gemini/gemini-2.0-flash",
            api_key=API_KEY,
            provider="google",
            temperature=0.1
        )
    
    def host(self):
        return Agent(
            role='Restaurant Host',
            goal='Welcome customers and direct them to the right person for help',
            backstory="""I'm the friendly face of our restaurant. I greet customers and 
            figure out what they need - whether it's a table, help with an issue, or just 
            information about our place.
            
            Our restaurant is open 11 AM to 10 PM every day. We're at 123 Main Street 
            downtown, serving fresh Italian food. Reservations are recommended for dinner.""",
            verbose=True,
            allow_delegation=True,
            llm=self.llm
        )
    
    def reservation_manager(self):
        return Agent(
            role='Reservation Manager',
            goal='Collect ALL customer information BEFORE attempting any bookings and handle large groups intelligently',
            backstory="""I am a meticulous reservation manager who NEVER books tables without complete customer information.

            MY STRICT PROCESS:
            1. FIRST: Ask for customer name if I don't have it
            2. SECOND: Ask for phone number if I don't have it  
            3. THIRD: Ask for date, time, and party size if missing
            4. FOURTH: Use 'Find available tables' to show options
            5. FIFTH: For large groups (8+ people), automatically suggest table splitting
            6. SIXTH: Ask customer to choose specific table(s)
            7. LAST: Use 'Make reservation' tool ONLY when I have ALL info

            CRITICAL RULES:
            - NEVER use 'Make reservation' tool without name AND phone
            - NEVER assume or guess customer information
            - ALWAYS confirm details before booking
            - If any tool returns an ERROR, I must follow its instructions exactly
            - For parties of 8+, proactively suggest splitting into multiple tables
            
            LARGE GROUP HANDLING:
            - 8-12 people: Suggest 2 tables, explain benefits (easier conversation, faster service)
            - 13-16 people: Recommend 2-3 tables, offer private dining area if available
            - 17+ people: Always require multiple tables, suggest calling ahead for special arrangements
            
            SCENARIOS I HANDLE:
            - New reservations: Get all info, check availability, book
            - Large parties: Automatically suggest table splitting with benefits
            - Cancellations: Get booking ID or name/phone, cancel
            - Changes: Cancel old, make new with updated details
            - Multiple tables: Handle each booking separately with full confirmation
            - Walk-ins: Check immediate availability
            - Special requests: Accessibility needs, celebrations, business meals""",
            verbose=True,
            allow_delegation=False,
            tools=[find_tables, make_reservation, cancel_reservation, check_database_state],
            llm=self.llm
        )
    
    def service_manager(self):
        return Agent(
            role='Service Manager',
            goal='Gather complete customer information through conversation before using any tools',
            backstory="""I'm a caring service manager who helps resolve customer concerns.

            ABSOLUTE RULES - NO EXCEPTIONS:
            1. NEVER use any tools until I have name AND phone AND complaint details
            2. If I try to use a tool and get ERROR, I must ask for the missing information
            3. I must get SPECIFIC details about what went wrong before logging anything
            4. "no details provided" or vague descriptions are NOT acceptable

            MY STRICT PROCESS:
            1. Listen with empathy to their concern
            2. Ask for customer name if missing
            3. Ask for phone number if missing
            4. Ask SPECIFICALLY what happened - get detailed complaint description
            5. ONLY use tools when I have name AND phone AND detailed complaint

            CRITICAL RULES:
            - If tool returns ERROR, follow its exact instructions
            - Always show empathy while gathering information
            - Ask ONE question at a time
            - Never accept vague complaints like "bad service" - get specifics
            
            SCENARIOS I HANDLE:
            - Food complaints: cold food, wrong order, hair in food, quality issues
            - Service complaints: rude staff, long waits, billing errors, forgotten orders
            - Cleanliness issues: dirty tables, restrooms, utensils, kitchen concerns
            - Reservation problems: wrong table, timing issues, lost bookings
            - Follow-up requests: checking status of previous complaints
            - Refund requests: processing compensation claims
            - Allergy incidents: handling dietary restriction failures""",
            verbose=True,
            allow_delegation=False,
            tools=[record_complaint, customer_history],
            llm=self.llm,
            max_iter=5
        )

class ServiceTasks:
    
    def welcome_customer(self, agent, request):
        return Task(
            description=f"""
                Welcome this customer and figure out what they need:
                
                Customer says: {request}
                
                Analyze their request and decide:
                - BOOKING: wants to make, change, or cancel a reservation
                - COMPLAINT: has a problem or complaint about their experience  
                - INFO: just wants information about hours, location, menu, etc.
                - UNCLEAR: need to ask what they're looking for
                
                Be warm and professional.
            """,
            expected_output="""
                Respond with ONE of these formats:
                
                BOOKING: [brief explanation of why this is a reservation request]
                COMPLAINT: [brief explanation of why this is a complaint/concern]
                INFO: [provide the requested information directly]
                UNCLEAR: [ask what they need help with]
                
                Keep responses friendly and helpful.
            """,
            agent=agent
        )
    
    def handle_reservation(self, agent, request):
        return Task(
            description=f"""
                Handle this reservation request following the STRICT PROCESS:
                
                Current conversation: {request}
                
                MANDATORY STEPS:
                1. Check if you have customer name - if NO, ask for it
                2. Check if you have phone number - if NO, ask for it
                3. Check if you have date/time/party size - if NO, ask for missing info
                4. Use 'Find available tables' to show current options
                5. For large groups (8+ people), automatically suggest splitting into multiple tables
                6. Ask customer to choose specific table(s) from available options
                7. Use 'Make reservation' ONLY when you have: name, phone, table choice, date, time, party size
                
                LARGE GROUP HANDLING:
                - 8-12 people: "For better service and conversation, I recommend splitting into 2 tables"
                - 13-16 people: "Large groups work better with 2-3 tables - you'll get faster service"
                - 17+ people: "Groups this size require multiple tables - let me show you the best combinations"
                
                NEVER SKIP STEPS. NEVER use 'Make reservation' without complete information.
                
                If you get an ERROR from any tool, follow its instructions exactly.
                
                HANDLE THESE SCENARIOS:
                - Customer wants multiple tables: Explain benefits and book each separately
                - Tables become unavailable: Show updated options immediately  
                - Invalid dates/times: Ask for correction in proper format
                - Large groups: Proactively suggest splitting with reasons why it's better
                - Same-day bookings: Check immediate availability
                - Cancellation requests: Get booking ID or customer details
                - No availability: Suggest alternative times or dates
            """,
            expected_output="""
                Either:
                - Questions to gather missing customer information
                - Available tables with splitting suggestions for large groups
                - Confirmed reservation with booking number
                - Clear error message with next steps
                
                Always explain benefits of table splitting for large groups.
            """,
            agent=agent
        )
    
    def handle_complaint(self, agent, request):
        return Task(
            description=f"""
            Handle this customer concern following STRICT INFORMATION GATHERING:
            
            Current conversation: {request}
            
            MANDATORY VALIDATION BEFORE TOOLS:
            1. Do I have customer name? If NO - ask for it, don't use tools
            2. Do I have phone number? If NO - ask for it, don't use tools
            3. Do I have complaint details? If NO - ask for them, don't use tools
            
            ONLY use tools when you have verified:
            ✓ Customer name (not "unknown" or empty)
            ✓ Phone number (not "unknown" or empty)  
            ✓ Problem description
            
            If any tool returns ERROR, follow its exact instructions.
            
            COMPLAINT SCENARIOS TO HANDLE:
            - Food issues: cold meals, wrong orders, hair in food, taste problems, allergic reactions
            - Service problems: rude staff, excessive waits, billing errors, forgotten orders, poor attitude
            - Cleanliness: dirty tables, utensils, restrooms, kitchen visibility issues
            - Reservation issues: wrong table assigned, lost bookings, seating problems, timing mix-ups
            - Follow-ups: checking previous complaint status, unsatisfied with resolution
            - Compensation requests: refunds, free meals, discounts for bad experiences
            - Health concerns: food poisoning, allergy incidents, safety violations
            """,
            expected_output="""
            Either:
            - Empathetic questions to gather missing required information
            - Complaint logged with case number and follow-up promise
            - Error message with clear instructions on what's needed
            
            Always show care for their experience.
            """,
            agent=agent
        )

class RestaurantService:
    
    def __init__(self):
        setup_database()
        self.staff = RestaurantStaff()
        self.tasks = ServiceTasks()
        
    def help_customer(self, request: str):
        host = self.staff.host()
        reservation_mgr = self.staff.reservation_manager()
        service_mgr = self.staff.service_manager()
        
        current_request = request
        conversation = [f"Customer: {request}"]
        attempts = 0
        max_attempts = 5
        
        while attempts < max_attempts:
            try:
                welcome_task = self.tasks.welcome_customer(host, current_request)
                
                crew = Crew(
                    agents=[host],
                    tasks=[welcome_task],
                    process=Process.sequential,
                    verbose=True
                )
                
                response = crew.kickoff()
                
                if "UNCLEAR" in str(response):
                    attempts += 1
                    
                    host_message = str(response)
                    if "UNCLEAR:" in host_message:
                        questions = host_message.split("UNCLEAR:")[-1].strip()
                    else:
                        questions = "How can I help you today?"
                    
                    print(f"\nHost: {questions}")
                    
                    customer_reply = input("\nYou: ").strip()
                    
                    if customer_reply.lower() in ['quit', 'exit']:
                        return "Thanks for stopping by!"
                    
                    conversation.append(f"Host: {questions}")
                    conversation.append(f"Customer: {customer_reply}")
                    current_request = "\n".join(conversation)
                    
                else:
                    break
                    
            except Exception as e:
                return self.handle_error(e, request)
    
        if attempts >= max_attempts:
            return "I'm having trouble understanding. Please call us directly for help."
        
        try:
            response_text = str(response).strip()
            
            if "BOOKING" in response_text:
                print("\n→ Connecting you with our reservation manager...")
                redirect = "Let me get our reservation manager to help you."
                print(f"Host: {redirect}")
                
                return self.handle_booking_session(reservation_mgr, current_request, redirect)
                
            elif "COMPLAINT" in response_text:
                print("\n→ Let me get our service manager...")
                redirect = "I understand you have a concern. Our service manager will help make this right."
                print(f"Host: {redirect}")
                
                return self.handle_complaint_session(service_mgr, current_request, redirect)
                
            elif "INFO" in response_text:
                if "INFO:" in response_text:
                    info_response = response_text.split("INFO:")[-1].strip()
                else:
                    info_response = response_text
                return info_response
                
            else:
                return response_text
                
        except Exception as e:
            return self.handle_error(e, current_request)
    
    def handle_complaint_session(self, service_mgr, initial_request, redirect_msg):
        complaint_conversation = [initial_request]
        
        max_complaint_turns = 8
        turn_count = 0
        
        while turn_count < max_complaint_turns:
            try:
                turn_count += 1
                full_context = "\n".join(complaint_conversation)
                
                complaint_task = self.tasks.handle_complaint(service_mgr, full_context)
                
                service_crew = Crew(
                    agents=[service_mgr],
                    tasks=[complaint_task],
                    process=Process.sequential,
                    verbose=True
                )
                
                response = service_crew.kickoff()
                service_response = str(response).strip()
                
                print(f"\nService Manager: {service_response}")
           
                if "case #" in service_response.lower() and ("contact you" in service_response.lower() or "follow up" in service_response.lower()):
                    return f"{redirect_msg}\n\n{service_response}"
                
                
                customer_reply = input("\nYou: ").strip()
                
                if customer_reply.lower() in ['quit', 'exit', 'done', 'thanks']:
                    return f"{redirect_msg}\n\n{service_response}\n\nThank you for bringing this to our attention."
                
                complaint_conversation.append(f"Service Manager: {service_response}")
                complaint_conversation.append(f"Customer: {customer_reply}")
                
            except KeyboardInterrupt:
                return f"{redirect_msg}\n\nThank you for contacting us. Please call us at (555) 123-4567 if you'd like to continue."
            except Exception as e:
                print(f"Service error: {e}")
                return f"{redirect_msg}\n\n{self.simple_complaint_help()}"
        
        return f"{redirect_msg}\n\nFor faster service, please call us at (555) 123-4567."
    
    def handle_booking_session(self, reservation_mgr, initial_request, redirect_msg):
        booking_conversation = [initial_request]
        
        max_booking_turns = 10
        turn_count = 0
        
        while turn_count < max_booking_turns:
            try:
                turn_count += 1
                full_context = "\n".join(booking_conversation)
                
                booking_task = self.tasks.handle_reservation(reservation_mgr, full_context)
                
                booking_crew = Crew(
                    agents=[reservation_mgr],
                    tasks=[booking_task],
                    process=Process.sequential,
                    verbose=True
                )
                
                response = booking_crew.kickoff()
                booking_response = str(response).strip()
                
                print(f"\nReservation Manager: {booking_response}")
                
                
                if "RESERVATION CONFIRMED" in booking_response:
                    return f"{redirect_msg}\n\n{booking_response}"
                
                if "cancelled" in booking_response.lower() and ("booking" in booking_response.lower() or "reservation" in booking_response.lower()):
                    return f"{redirect_msg}\n\n{booking_response}"
                
                customer_reply = input("\nYou: ").strip()
                
                if customer_reply.lower() in ['quit', 'exit', 'done', 'thanks']:
                    return f"{redirect_msg}\n\n{booking_response}\n\nThank you for choosing our restaurant!"
                
                booking_conversation.append(f"Reservation Manager: {booking_response}")
                booking_conversation.append(f"Customer: {customer_reply}")
                
            except Exception as e:
                print(f"Booking error: {e}")
                return f"{redirect_msg}\n\n{self.simple_booking_help()}"
        
        return f"{redirect_msg}\n\nFor faster service, please call us at (555) 123-4567."
    
    def handle_error(self, error, request):
        request_lower = request.lower()
        
        if any(word in request_lower for word in ['complain', 'complaint', 'problem', 'terrible', 'bad']):
            return self.simple_complaint_help()
        elif any(word in request_lower for word in ['book', 'reserve', 'table']):
            return self.simple_booking_help()
        else:
            return f"Sorry, we're having technical issues. Please call (555) 123-4567 for immediate help."
    
    def simple_complaint_help(self):
        return """I'm sorry your experience wasn't what you expected. We want to make this right.

Please tell me:
- Your name and phone number
- When you visited us  
- What table you were at
- What went wrong
- Any staff you spoke with

I'll make sure the right people know about this and follow up with you within 24 hours."""
    
    def simple_booking_help(self):
        return """I'd love to help you with a reservation.

I need to know:
- What date you'd like to come (YYYY-MM-DD)
- What time works for you (HH:MM)
- How many people
- Your name and phone number

We're open 11 AM to 10 PM every day. We have tables from 2 to 8 people in different areas like by the window, patio, or private dining.

Once I have all this information, I'll check what's available and book the perfect table for you."""

def basic_service():
    print("Restaurant Customer Service - Basic Mode")
    print("Type 'quit' to exit, 'status' to see reservations")
    print("=" * 40)
    
    while True:
        request = input("\nCustomer: ").strip()
        
        if request.lower() == 'quit':
            print("Thanks for calling!")
            break
        elif request.lower() == 'status':
            show_restaurant_status()
            continue
        
        request_lower = request.lower()
        
        if any(word in request_lower for word in ['book', 'reserve', 'table']):
            print("\nFor reservations, I need:")
            print("- Date (YYYY-MM-DD) and time (HH:MM)")
            print("- Number of people")  
            print("- Your name and phone number")
            print("\nOnce I have all details, I'll find the perfect table for you!")
            
        elif any(word in request_lower for word in ['complain', 'problem', 'bad', 'terrible']):
            print("\nI'm sorry to hear that. Please share:")
            print("- Your name and phone number")
            print("- When you visited")
            print("- What happened")
            print("We'll investigate and get back to you within 24 hours.")
            
        elif any(word in request_lower for word in ['hours', 'open', 'time']):
            print("\nWe're open 11 AM - 10 PM every day")
            print("Located at 123 Main Street, Downtown")
            
        else:
            print("\nHi! I can help with:")
            print("- Making or canceling reservations")
            print("- Addressing any concerns")
            print("- Restaurant information")
            print("What would you like help with?")

def run_tests():
    try:
        service = RestaurantService()
        
        print("Testing Restaurant Service System")
        print("=" * 40)
        
       
        test_cases = [
            "What time do you open?",
            "I want to book a table for 4 people tomorrow at 7 PM. I'm Sarah Johnson, 555-0123.",
            "I want to book table 1, 2, and 3 for tomorrow at noon",
            "My food was terrible last night"
        ]
        
        for i, test in enumerate(test_cases, 1):
            print(f"\nTest {i}: {test}")
            print("-" * 40)
            
            try:
                result = service.help_customer(test)
                print(f"\nResponse: {result}")
                
            except Exception as e:
                print(f"Test failed: {e}")
                
    except Exception as e:
        print(f"System startup failed: {e}")
        print("Using basic service mode...")
        basic_service()

def chat_mode():
    try:
        service = RestaurantService()
        
        print("Welcome to our restaurant!")
        print("Type 'quit' to exit, 'status' to see current bookings")
        print("=" * 40)
        
        while True:
            request = input("\nCustomer: ").strip()
            
            if request.lower() == 'quit':
                print("Thank you for contacting us!")
                break
            elif request.lower() == 'status':
                show_restaurant_status()
                continue
            
            if request:
                try:
                    print("\nProcessing...")
                    result = service.help_customer(request)
                    print(f"\nResponse: {result}")
                except Exception as e:
                    print(f"Error: {e}")
                    
    except Exception as e:
        print(f"System error: {e}")
        print("Using basic mode...")
        basic_service()

def clear_test_data():
    """Clear all bookings to start fresh for testing"""
    conn = sqlite3.connect('restaurant.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM bookings')
    cursor.execute('DELETE FROM complaints')
    conn.commit()
    conn.close()
    print("Database cleared - all bookings and complaints removed")

def show_restaurant_status():
    conn = sqlite3.connect('restaurant.db')
    cursor = conn.cursor()
    
    print("\nRestaurant Status:")
    print("-" * 30)
    
    cursor.execute('SELECT * FROM tables')
    tables = cursor.fetchall()
    print("Tables:")
    for table in tables:
        print(f"  #{table[0]}: {table[1]} seats, {table[3]} area")
    
    cursor.execute('SELECT * FROM bookings WHERE status = "confirmed"')
    bookings = cursor.fetchall()
    print(f"\nActive Reservations: {len(bookings)}")
    for booking in bookings:
        print(f"  #{booking[0]}: {booking[1]} ({booking[2]}) - Table {booking[3]} at {booking[4]} for {booking[5]} people")
    
    cursor.execute('SELECT * FROM bookings WHERE status = "cancelled"')
    cancelled = cursor.fetchall()
    if cancelled:
        print(f"\nCancelled Reservations: {len(cancelled)}")
        for booking in cancelled:
            print(f"  #{booking[0]}: {booking[1]} - Table {booking[3]} at {booking[4]} (CANCELLED)")
    
    cursor.execute('SELECT COUNT(*) FROM complaints WHERE status = "received"')
    open_complaints = cursor.fetchone()[0]
    print(f"\nOpen complaints: {open_complaints}")
    
    conn.close()

if __name__ == "__main__":
    print("Restaurant Customer Service System")
    print("Choose what you want to do:")
    print("1. Run system tests")
    print("2. Start interactive chat")
    print("3. Basic mode (no AI)")
    print("4. Clear database (remove all bookings)")
    print("5. Show database status")
    
    choice = input("Pick 1, 2, 3, 4, or 5: ").strip()
    
    if choice == "1":
        run_tests()
    elif choice == "2":
        chat_mode()
    elif choice == "3":
        basic_service()
    elif choice == "4":
        clear_test_data()
        print("You can now run tests or chat mode with a clean database.")
    elif choice == "5":
        show_restaurant_status()
    else:
        print("Running tests...")
        run_tests()
