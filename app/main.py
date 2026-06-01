from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from database import get_connection

app = FastAPI()

# ── 모델 정의 ──────────────────────────────
class Book(BaseModel):
    title: str
    author: str
    stock: int = 1

class Member(BaseModel):
    name: str
    email: str

class LoanRequest(BaseModel):
    book_id: int
    member_id: int

# ── 도서 API ───────────────────────────────
@app.post("/books")
def add_book(book: Book):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO books (title, author, stock) VALUES (%s, %s, %s) RETURNING book_id",
        (book.title, book.author, book.stock)
    )
    book_id = cur.fetchone()[0]
    conn.commit()
    cur.close(); conn.close()
    return {"book_id": book_id, "message": "도서 등록 완료"}

@app.get("/books")
def get_books():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM books")
    rows = cur.fetchall()
    cur.close(); conn.close()
    return [{"book_id": r[0], "title": r[1], "author": r[2], "stock": r[3]} for r in rows]

# ── 회원 API ───────────────────────────────
@app.post("/members")
def add_member(member: Member):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO members (name, email) VALUES (%s, %s) RETURNING member_id",
        (member.name, member.email)
    )
    member_id = cur.fetchone()[0]
    conn.commit()
    cur.close(); conn.close()
    return {"member_id": member_id, "message": "회원 등록 완료"}

@app.get("/members")
def get_members():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM members")
    rows = cur.fetchall()
    cur.close(); conn.close()
    return [{"member_id": r[0], "name": r[1], "email": r[2]} for r in rows]

# ── 대출/반납 API (트랜잭션) ───────────────
@app.post("/loans")
def loan_book(req: LoanRequest):
    conn = get_connection()
    cur = conn.cursor()
    try:
        # 재고 확인
        cur.execute("SELECT stock FROM books WHERE book_id = %s", (req.book_id,))
        row = cur.fetchone()
        if not row or row[0] < 1:
            raise HTTPException(status_code=400, detail="재고 없음")
        
        # 트랜잭션: 재고 차감 + 대출 기록 동시 처리
        cur.execute("UPDATE books SET stock = stock - 1 WHERE book_id = %s", (req.book_id,))
        cur.execute(
            "INSERT INTO loans (book_id, member_id) VALUES (%s, %s) RETURNING loan_id",
            (req.book_id, req.member_id)
        )
        loan_id = cur.fetchone()[0]
        conn.commit()
        return {"loan_id": loan_id, "message": "대출 완료"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close(); conn.close()

@app.post("/returns/{loan_id}")
def return_book(loan_id: int):
    conn = get_connection()
    cur = conn.cursor()
    try:
        # 대출 기록 확인
        cur.execute("SELECT book_id, return_date FROM loans WHERE loan_id = %s", (loan_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="대출 기록 없음")
        if row[1]:
            raise HTTPException(status_code=400, detail="이미 반납된 도서")
        
        # 트랜잭션: 반납일 기록 + 재고 복구
        cur.execute("UPDATE loans SET return_date = CURRENT_DATE WHERE loan_id = %s", (loan_id,))
        cur.execute("UPDATE books SET stock = stock + 1 WHERE book_id = %s", (row[0],))
        conn.commit()
        return {"message": "반납 완료"}
    except HTTPException:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        cur.close(); conn.close()

@app.get("/loans")
def get_loans():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT l.loan_id, b.title, m.name, l.loan_date, l.return_date
        FROM loans l
        JOIN books b ON l.book_id = b.book_id
        JOIN members m ON l.member_id = m.member_id
    """)
    rows = cur.fetchall()
    cur.close(); conn.close()
    return [{"loan_id": r[0], "title": r[1], "member": r[2], "loan_date": str(r[3]), "return_date": str(r[4]) if r[4] else None} for r in rows]