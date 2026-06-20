from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uuid # For generating a simple token

app = FastAPI(title="Authentication Service", version="1.0")

# Configuration CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins for simplicity. Restrict in production.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory user database (for demonstration purposes only)
# In a real application, this would be a secure database
USERS_DB = {
    "admin": "password123", # Example username and password
    "user": "securepass"
}

# Store active tokens (for demonstration)
ACTIVE_TOKENS = {}

class UserLogin(BaseModel):
    username: str
    password: str

@app.post("/login")
async def login_user(user: UserLogin):
    if user.username not in USERS_DB or USERS_DB[user.username] != user.password:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    # Generate a simple token (UUID for demo, use JWT in production)
    token = str(uuid.uuid4())
    ACTIVE_TOKENS[token] = user.username
    
    return {"message": "Login successful", "token": token}

# You can add a logout endpoint if needed, but for this simple setup,
# clearing the token on the client side is sufficient for demo purposes.
# @app.post("/logout")
# async def logout_user(token: str = Header(...)):
#     if token in ACTIVE_TOKENS:
#         del ACTIVE_TOKENS[token]
#         return {"message": "Logout successful"}
#     raise HTTPException(status_code=400, detail="Invalid token")

if __name__ == "__main__":
    import uvicorn
    # Run this on a different port than main.py if they are to run simultaneously
    uvicorn.run(app, host="0.0.0.0", port=8001)