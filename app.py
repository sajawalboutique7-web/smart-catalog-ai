import streamlit as st
from supabase import create_client
from PIL import Image
import imagehash, io, fitz, requests, json, os, re
from datetime import date, datetime, timedelta
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm

st.set_page_config(page_title="Smart Catalog AI", page_icon="🧱", layout="wide")

def get_cfg():
    try:
        return st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_ANON_KEY"]
    except Exception:
        return os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_ANON_KEY")

url, key = get_cfg()
if not url or not key:
    st.error("Supabase کی معلومات موجود نہیں۔ README میں دی گئی ہدایات کے مطابق Secrets شامل کریں۔")
    st.stop()

@st.cache_resource
def client():
    return create_client(url, key)

sb = client()

def db(table):
    return sb.table(table)

def notify_error(e):
    st.error(f"خرابی: {str(e)}")

def current_user():
    return st.session_state.get("user")

def profile():
    u = current_user()
    if not u: return None
    try:
        res = db("profiles").select("*").eq("id", u.id).single().execute()
        return res.data
    except Exception:
        return {"id": u.id, "email": u.email, "role": "employee", "full_name": u.email}

def is_admin(p):
    return p and p.get("role") in ("owner", "manager")

def money(v):
    try: return f"Rs. {float(v):,.2f}"
    except: return "Rs. 0.00"

def upload_file(bucket, path, data, content_type):
    sb.storage.from_(bucket).upload(path, data, {"content-type": content_type, "upsert": "true"})
    return sb.storage.from_(bucket).get_public_url(path)

def get_products():
    return db("products").select("*").order("created_at", desc=True).execute().data or []

def get_product_image_hash(p):
    if not p.get("image_url"): return None
    try:
        r = requests.get(p["image_url"], timeout=12)
        r.raise_for_status()
        return imagehash.phash(Image.open(io.BytesIO(r.content)).convert("RGB"))
    except Exception:
        return None

if not current_user():
    st.title("🧱 Smart Catalog AI")
    st.caption("آپ کے شو روم کا ڈیجیٹل کیٹلاگ، کوٹیشن اور اسٹاک سسٹم")
    tab1, tab2 = st.tabs(["لاگ اِن", "نیا اکاؤنٹ"])
    with tab1:
        email = st.text_input("ای میل", key="login_email")
        password = st.text_input("پاس ورڈ", type="password", key="login_pw")
        if st.button("لاگ اِن", type="primary"):
            try:
                res = sb.auth.sign_in_with_password({"email": email, "password": password})
                st.session_state.user = res.user
                st.rerun()
            except Exception as e: notify_error(e)
    with tab2:
        name = st.text_input("پورا نام", key="reg_name")
        email2 = st.text_input("ای میل", key="reg_email")
        pw2 = st.text_input("پاس ورڈ (کم از کم 8 حروف)", type="password", key="reg_pw")
        if st.button("اکاؤنٹ بنائیں"):
            try:
                res = sb.auth.sign_up({"email": email2, "password": pw2, "options": {"data": {"full_name": name}}})
                st.success("اکاؤنٹ کی درخواست مکمل۔ اگر ای میل تصدیق فعال ہے تو اپنے ای میل میں تصدیقی لنک کھولیں، پھر لاگ اِن کریں۔")
            except Exception as e: notify_error(e)
    st.stop()

p = profile()
with st.sidebar:
    st.title("🧱 Smart Catalog AI")
    st.write(f"خوش آمدید، **{p.get('full_name') or current_user().email}**")
    st.caption(f"رول: {p.get('role', 'employee')}")
    page = st.radio("مین مینیو", ["ڈیش بورڈ", "پروڈکٹ کیٹلاگ", "PDF لائبریری", "تصویر سے سرچ", "اردو AI اسسٹنٹ", "کوٹیشن", "اسٹاک مینجمنٹ", "ملازمین"])
    if st.button("لاگ آؤٹ"):
        sb.auth.sign_out()
        st.session_state.clear()
        st.rerun()

st.title(page)

if page == "ڈیش بورڈ":
    try:
        products = get_products()
        docs = db("documents").select("id", count="exact").execute()
        low = db("products").select("*").execute().data or []
        low_count = sum(1 for x in low if float(x.get("stock_qty") or 0) <= float(x.get("min_stock") or 0))
        a,b,c = st.columns(3)
        a.metric("کل پروڈکٹس", len(products))
        b.metric("PDF کیٹلاگ", docs.count or 0)
        c.metric("کم اسٹاک", low_count)
        st.subheader("حالیہ پروڈکٹس")
        st.dataframe([{"نام":x["name"], "آرٹیکل نمبر":x.get("sku"), "قیمت":money(x.get("sale_price")), "اسٹاک":x.get("stock_qty"), "یونٹ":x.get("unit")} for x in products[:12]], use_container_width=True)
    except Exception as e: notify_error(e)

elif page == "پروڈکٹ کیٹلاگ":
    products = get_products()
    with st.expander("➕ نیا پروڈکٹ شامل کریں", expanded=not products):
        with st.form("new_product"):
            name = st.text_input("پروڈکٹ نام *")
            sku = st.text_input("آرٹیکل / SKU نمبر")
            category = st.selectbox("قسم", ["Tiles", "Sanitary Ware", "Vanity", "Faucet", "Shower", "Accessories", "Other"])
            brand = st.text_input("برانڈ")
            desc = st.text_area("تفصیل / سائز / رنگ")
            price = st.number_input("فروخت قیمت (PKR)", min_value=0.0, step=100.0)
            cost = st.number_input("خرید قیمت (صرف مجاز رول)", min_value=0.0, step=100.0) if p.get("role") in ("owner","manager") else 0.0
            unit = st.selectbox("یونٹ", ["SQFT", "SQM", "Box", "Piece", "Set", "Unit", "Carton"])
            qty = st.number_input("ابتدائی اسٹاک", min_value=0.0, step=1.0)
            min_qty = st.number_input("کم اسٹاک کی حد", min_value=0.0, step=1.0)
            box_sqft = st.number_input("ایک باکس میں SQFT (اگر لاگو ہو)", min_value=0.0, step=0.1)
            image_file = st.file_uploader("پروڈکٹ تصویر", type=["jpg","jpeg","png","webp"])
            submitted = st.form_submit_button("محفوظ کریں")
            if submitted:
                if not name.strip():
                    st.warning("پروڈکٹ نام ضروری ہے۔")
                else:
                    try:
                        image_url = None
                        if image_file:
                            ext = image_file.name.split(".")[-1].lower()
                            image_url = upload_file("product-images", f"{datetime.utcnow().timestamp()}_{re.sub(r'[^a-zA-Z0-9_-]','_',sku or name)}.{ext}", image_file.getvalue(), image_file.type)
                        rec = {"name":name, "sku":sku, "category":category, "brand":brand, "description":desc, "sale_price":price, "purchase_price":cost, "unit":unit, "stock_qty":qty, "min_stock":min_qty, "box_sqft":box_sqft, "image_url":image_url}
                        db("products").insert(rec).execute()
                        st.success("پروڈکٹ محفوظ ہو گیا۔")
                        st.rerun()
                    except Exception as e: notify_error(e)
    st.subheader("موجودہ پروڈکٹس")
    q = st.text_input("نام، آرٹیکل نمبر، برانڈ یا تفصیل سے تلاش")
    shown = [x for x in products if not q or q.lower() in " ".join(str(x.get(k) or "") for k in ("name","sku","brand","description","category")).lower()]
    for x in shown:
        with st.container(border=True):
            col1,col2 = st.columns([1,3])
            with col1:
                if x.get("image_url"): st.image(x["image_url"], use_container_width=True)
            with col2:
                st.markdown(f"**{x['name']}** — `{x.get('sku') or 'SKU نہیں'}`")
                st.write(f"{x.get('category')} | {x.get('brand') or ''} | {x.get('description') or ''}")
                st.write(f"قیمت: {money(x.get('sale_price'))} / {x.get('unit')} | اسٹاک: {x.get('stock_qty')} {x.get('unit')}")
                if is_admin(p):
                    with st.expander("پروڈکٹ میں ترمیم / حذف"):
                        np = st.number_input("نئی فروخت قیمت", min_value=0.0, value=float(x.get("sale_price") or 0), key=f"price{x['id']}")
                        ns = st.number_input("نیا اسٹاک", min_value=0.0, value=float(x.get("stock_qty") or 0), key=f"stock{x['id']}")
                        if st.button("اپ ڈیٹ", key=f"upd{x['id']}"):
                            db("products").update({"sale_price":np,"stock_qty":ns}).eq("id",x["id"]).execute()
                            st.rerun()
                        if st.button("حذف کریں", key=f"del{x['id']}"):
                            db("products").delete().eq("id",x["id"]).execute()
                            st.rerun()

elif page == "PDF لائبریری":
    st.write("PDF اپ لوڈ کریں؛ سافٹ ویئر اس کا متن نکال کر سرچ کے لیے محفوظ کرے گا۔")
    pdf = st.file_uploader("PDF کیٹلاگ / پرائس لسٹ", type=["pdf"])
    title = st.text_input("فائل کا نام / کیٹلاگ کا عنوان")
    if st.button("PDF اپ لوڈ اور انڈیکس کریں", disabled=not pdf):
        try:
            raw = pdf.getvalue()
            doc = fitz.open(stream=raw, filetype="pdf")
            pages = []
            for i, pg in enumerate(doc):
                pages.append(f"[صفحہ {i+1}]\n{pg.get_text()}")
            full_text = "\n\n".join(pages)
            path = f"{datetime.utcnow().timestamp()}_{re.sub(r'[^a-zA-Z0-9_-]','_',pdf.name)}"
            file_url = upload_file("catalog-pdfs", path, raw, "application/pdf")
            db("documents").insert({"title":title or pdf.name,"file_name":pdf.name,"file_url":file_url,"extracted_text":full_text}).execute()
            st.success(f"PDF محفوظ ہو گئی۔ {len(doc)} صفحات پڑھے گئے۔")
        except Exception as e: notify_error(e)
    st.subheader("PDF میں تلاش")
    term = st.text_input("مثلاً article number، tile size، product name")
    docs = db("documents").select("*").order("created_at", desc=True).execute().data or []
    if term:
        hits = []
        for d in docs:
            txt = d.get("extracted_text") or ""
            for m in re.finditer(re.escape(term), txt, re.I):
                hits.append((d, txt[max(0,m.start()-220):m.end()+320]))
        if not hits: st.info("کوئی نتیجہ نہیں ملا۔")
        for d, snippet in hits[:30]:
            st.markdown(f"**{d['title']}**")
            st.code(snippet, language=None)
            st.markdown(f"[PDF کھولیں]({d['file_url']})")
    else:
        for d in docs:
            st.markdown(f"- [{d['title']}]({d['file_url']})")

elif page == "تصویر سے سرچ":
    st.write("پروڈکٹ کی تصویر اپ لوڈ کریں۔ یہ محفوظ شدہ تصاویر کے ساتھ بصری مماثلت چیک کرے گا۔")
    query_img = st.file_uploader("تصویر اپ لوڈ کریں", type=["jpg","jpeg","png","webp"])
    if query_img and st.button("ملتے جلتے پروڈکٹس تلاش کریں"):
        try:
            target = imagehash.phash(Image.open(query_img).convert("RGB"))
            matches = []
            for prod in get_products():
                h = get_product_image_hash(prod)
                if h is not None:
                    dist = target - h
                    matches.append((dist,prod))
            matches.sort(key=lambda z:z[0])
            if not matches: st.warning("ابھی کسی پروڈکٹ کی تصویر محفوظ نہیں۔ پہلے کیٹلاگ میں تصاویر شامل کریں۔")
            for dist,prod in matches[:10]:
                with st.container(border=True):
                    c1,c2=st.columns([1,3])
                    with c1:
                        if prod.get("image_url"): st.image(prod["image_url"], use_container_width=True)
                    with c2:
                        st.markdown(f"**{prod['name']}** — `{prod.get('sku') or 'SKU موجود نہیں'}`")
                        st.write(f"قیمت: {money(prod.get('sale_price'))} | یونٹ: {prod.get('unit')}")
                        st.caption(f"تصویری مماثلت کا فاصلہ: {dist} (کم نمبر زیادہ مماثلت)")
        except Exception as e: notify_error(e)

elif page == "اردو AI اسسٹنٹ":
    st.write("اپنے پروڈکٹ، قیمت یا PDF کیٹلاگ کے بارے میں اردو میں سوال کریں۔")
    question = st.text_input("آپ کا سوال")
    if st.button("جواب حاصل کریں") and question:
        corpus = []
        for x in get_products():
            corpus.append(f"پروڈکٹ: {x['name']} | آرٹیکل: {x.get('sku')} | برانڈ: {x.get('brand')} | تفصیل: {x.get('description')} | قیمت: {x.get('sale_price')} PKR فی {x.get('unit')} | اسٹاک: {x.get('stock_qty')}")
        docs = db("documents").select("title,extracted_text").execute().data or []
        for d in docs:
            corpus.append(f"PDF: {d['title']}\n{(d.get('extracted_text') or '')[:12000]}")
        words = set(re.findall(r'\w+', question.lower()))
        scored=[]
        for item in corpus:
            score=sum(1 for w in words if len(w)>1 and w in item.lower())
            if score: scored.append((score,item))
        scored.sort(reverse=True)
        context="\n\n".join(x[1] for x in scored[:6])
        if not context:
            st.info("اس سوال کے لیے کیٹلاگ میں واضح معلومات نہیں ملیں۔ پروڈکٹ کا نام یا آرٹیکل نمبر لکھیں، یا متعلقہ PDF اپ لوڈ کریں۔")
        else:
            groq_key = None
            try: groq_key = st.secrets.get("GROQ_API_KEY")
            except: pass
            if groq_key:
                try:
                    resp=requests.post("https://api.groq.com/openai/v1/chat/completions",headers={"Authorization":f"Bearer {groq_key}","Content-Type":"application/json"},json={"model":"llama-3.3-70b-versatile","messages":[{"role":"system","content":"آپ پاکستانی ٹائل شو روم کے اردو اسسٹنٹ ہیں۔ صرف دیے گئے کیٹلاگ سیاق سے جواب دیں۔ قیمت یا SKU کبھی نہ گھڑیں؛ نامعلوم ہو تو واضح کہیں۔ جواب اردو میں دیں۔"},{"role":"user","content":f"سوال: {question}\n\nکیٹلاگ معلومات:\n{context}"}],"temperature":0.1},timeout=45)
                    resp.raise_for_status()
                    st.markdown(resp.json()["choices"][0]["message"]["content"])
                except Exception as e:
                    st.warning("آن لائن AI جواب دستیاب نہیں؛ نیچے کیٹلاگ سے ملنے والی اصل معلومات ہیں۔")
                    st.write(context)
            else:
                st.info("یہ جواب کیٹلاگ میں ملنے والے اصل ریکارڈ پر مبنی ہے۔ تخلیقی AI جواب کے لیے اختیاری GROQ_API_KEY شامل کریں۔")
                st.write(context)

elif page == "کوٹیشن":
    products=get_products()
    customers=db("customers").select("*").order("created_at",desc=True).execute().data or []
    with st.expander("نیا کسٹمر شامل کریں"):
        with st.form("customer"):
            cn=st.text_input("کسٹمر نام")
            phone=st.text_input("فون نمبر")
            address=st.text_area("پتہ")
            if st.form_submit_button("کسٹمر محفوظ کریں"):
                try:
                    db("customers").insert({"name":cn,"phone":phone,"address":address}).execute()
                    st.success("کسٹمر محفوظ ہو گیا"); st.rerun()
                except Exception as e: notify_error(e)
    if not customers: st.info("پہلے کسٹمر شامل کریں۔")
    else:
        with st.form("quote_form"):
            cust=st.selectbox("کسٹمر",customers,format_func=lambda x:f"{x['name']} ({x.get('phone') or 'فون نہیں'})")
            chosen=st.multiselect("پروڈکٹس",products,format_func=lambda x:f"{x['name']} — {x.get('sku') or ''} — {money(x.get('sale_price'))}")
            qtys={}
            for x in chosen: qtys[x["id"]]=st.number_input(f"{x['name']} کی مقدار ({x.get('unit')})",min_value=0.01,value=1.0,key=f"q{x['id']}")
            discount=st.number_input("ڈسکاؤنٹ (PKR)",min_value=0.0,step=100.0)
            delivery=st.number_input("ڈیلیوری چارجز (PKR)",min_value=0.0,step=100.0)
            validity=st.number_input("کوٹیشن کی مدت (دن)",min_value=1,max_value=90,value=7)
            submit=st.form_submit_button("کوٹیشن بنائیں")
            if submit and chosen:
                try:
                    subtotal=sum(float(x.get("sale_price") or 0)*qtys[x["id"]] for x in chosen)
                    total=max(0,subtotal-discount+delivery)
                    quote=db("quotations").insert({"customer_id":cust["id"],"subtotal":subtotal,"discount":discount,"delivery":delivery,"total":total,"valid_until":(date.today()+timedelta(days=validity)).isoformat(),"status":"Draft","created_by":current_user().id}).execute().data[0]
                    items=[{"quotation_id":quote["id"],"product_id":x["id"],"product_name":x["name"],"sku":x.get("sku"),"qty":qtys[x["id"]],"unit":x.get("unit"),"unit_price":x.get("sale_price"),"line_total":float(x.get("sale_price") or 0)*qtys[x["id"]]} for x in chosen]
                    db("quotation_items").insert(items).execute()
                    st.success(f"کوٹیشن #{quote['id']} محفوظ ہو گئی۔ اسٹاک ابھی کم نہیں ہوا۔")
                except Exception as e: notify_error(e)
    st.subheader("پچھلی کوٹیشنز")
    qs=db("quotations").select("*,customers(name,phone)").order("created_at",desc=True).execute().data or []
    for q in qs:
        with st.container(border=True):
            st.write(f"**کوٹیشن #{q['id']}** | {q.get('customers',{}).get('name','')} | {money(q.get('total'))} | {q.get('status')} | Valid till {q.get('valid_until')}")
            if st.button("PDF تیار کریں",key=f"pdf{q['id']}"):
                try:
                    items=db("quotation_items").select("*").eq("quotation_id",q["id"]).execute().data or []
                    buf=io.BytesIO(); c=canvas.Canvas(buf,pagesize=A4); w,h=A4
                    c.setFont("Helvetica-Bold",16); c.drawString(20*mm,h-20*mm,"SMART CATALOG AI - QUOTATION")
                    c.setFont("Helvetica",10); c.drawString(20*mm,h-30*mm,f"Quote #{q['id']}   Date: {q.get('created_at','')[:10]}")
                    c.drawString(20*mm,h-38*mm,f"Customer: {q.get('customers',{}).get('name','')}   Phone: {q.get('customers',{}).get('phone','')}")
                    y=h-55*mm
                    c.drawString(20*mm,y,"Product"); c.drawString(95*mm,y,"Qty"); c.drawString(120*mm,y,"Unit Price"); c.drawString(165*mm,y,"Total")
                    y-=8*mm
                    for it in items:
                        c.drawString(20*mm,y,str(it["product_name"])[:38]); c.drawString(95*mm,y,str(it["qty"])); c.drawString(120*mm,y,str(it["unit_price"])); c.drawString(165*mm,y,str(round(it["line_total"],2))); y-=7*mm
                        if y<25*mm: c.showPage(); y=h-25*mm
                    y-=8*mm
                    c.drawString(120*mm,y,f"Subtotal: {q['subtotal']}"); y-=7*mm
                    c.drawString(120*mm,y,f"Discount: {q['discount']}"); y-=7*mm
                    c.drawString(120*mm,y,f"Delivery: {q['delivery']}"); y-=7*mm
                    c.setFont("Helvetica-Bold",12); c.drawString(120*mm,y,f"Grand Total: PKR {q['total']}")
                    c.save(); st.download_button("کوٹیشن PDF ڈاؤن لوڈ",buf.getvalue(),file_name=f"quotation_{q['id']}.pdf",mime="application/pdf",key=f"dl{q['id']}")
                except Exception as e: notify_error(e)
            if q.get("status") == "Draft" and is_admin(p):
                if st.button("Sent نشان لگائیں",key=f"sent{q['id']}"):
                    db("quotations").update({"status":"Sent"}).eq("id",q["id"]).execute(); st.rerun()

elif page == "اسٹاک مینجمنٹ":
    products=get_products()
    st.caption("ہر پروڈکٹ کا اپنا یونٹ ہے۔ باکس سے SQFT تبدیلی فی پروڈکٹ درج کی جا سکتی ہے؛ خودکار تبدیلی صرف تب استعمال کریں جب اس پروڈکٹ کا باکس کنورژن درج ہو۔")
    with st.expander("اسٹاک میں اضافہ / کمی"):
        prod=st.selectbox("پروڈکٹ",products,format_func=lambda x:f"{x['name']} ({x.get('sku') or ''})")
        typ=st.selectbox("حرکت",["Stock In","Adjustment","Sale / Dispatch"])
        qty=st.number_input("مقدار",min_value=0.01,value=1.0)
        note=st.text_input("نوٹ / حوالہ")
        if st.button("اسٹاک موومنٹ محفوظ کریں"):
            try:
                old=float(prod.get("stock_qty") or 0)
                delta=qty if typ=="Stock In" else -qty
                if typ=="Adjustment": delta=qty
                if old+delta<0: st.error("اسٹاک منفی نہیں ہو سکتا۔")
                else:
                    db("stock_movements").insert({"product_id":prod["id"],"movement_type":typ,"qty":qty,"note":note,"created_by":current_user().id}).execute()
                    db("products").update({"stock_qty":old+delta}).eq("id",prod["id"]).execute()
                    st.success("اسٹاک اپ ڈیٹ ہو گیا۔"); st.rerun()
            except Exception as e: notify_error(e)
    st.subheader("موجودہ اسٹاک")
    st.dataframe([{"پروڈکٹ":x["name"],"SKU":x.get("sku"),"اسٹاک":x.get("stock_qty"),"یونٹ":x.get("unit"),"کم اسٹاک حد":x.get("min_stock"),"حالت":"کم اسٹاک" if float(x.get("stock_qty") or 0)<=float(x.get("min_stock") or 0) else "ٹھیک"} for x in products],use_container_width=True)
    moves=db("stock_movements").select("*").order("created_at",desc=True).limit(100).execute().data or []
    st.subheader("اسٹاک موومنٹ ہسٹری")
    st.dataframe(moves,use_container_width=True)

elif page == "ملازمین":
    if not is_admin(p):
        st.warning("یہ حصہ صرف Owner یا Manager کے لیے ہے۔")
    else:
        st.write("ملازمین پہلے لاگ اِن اسکرین سے اپنا اکاؤنٹ بنائیں۔ پھر Owner یہاں ان کا رول مقرر کر سکتا ہے۔")
        users=db("profiles").select("*").order("created_at",desc=True).execute().data or []
        for u in users:
            c1,c2,c3=st.columns([3,2,1])
            c1.write(f"{u.get('full_name') or ''} — {u.get('email')}")
            role=c2.selectbox("رول",["employee","manager","owner"],index=["employee","manager","owner"].index(u.get("role","employee")),key=f"role{u['id']}")
            if c3.button("محفوظ",key=f"save{u['id']}"):
                db("profiles").update({"role":role}).eq("id",u["id"]).execute()
                st.success("رول اپ ڈیٹ ہو گیا"); st.rerun()
