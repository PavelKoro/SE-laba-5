from pydantic import BaseModel, EmailStr, Field

class UserCreate(BaseModel):
    login: str = Field(..., example="ivan.ivanov")
    first_name: str = Field(..., example="Иван")
    last_name: str = Field(..., example="Иванов")
    email: EmailStr = Field(..., example="ivan@gmail.com")
    password: str = Field(..., example="secret")

class UserCreateAdmin(BaseModel):
    login: str = Field(..., example="admin.user")
    first_name: str = Field(..., example="Иван")
    last_name: str = Field(..., example="Админов")
    email: EmailStr = Field(..., example="admin@admin.ru")
    password: str = Field(..., example="secret")

class UserLogin(BaseModel):
    login: str = Field(..., example="ivan.ivanov")
    password: str = Field(..., example="secret")
