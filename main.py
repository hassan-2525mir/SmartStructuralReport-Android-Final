# -*- coding: utf-8 -*-
"""بانک جامع ضوابط سازه ایران | پورت اندروید بر مبنای ویندوز 0.7.1"""
import os, sys, json, sqlite3, shutil, glob, io, math, copy, zipfile
from datetime import datetime
from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.core.window import Window
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle, Line, Ellipse
from kivy.properties import StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.spinner import Spinner
from kivy.uix.popup import Popup
from kivy.uix.image import Image
from kivy.uix.widget import Widget
from kivy.utils import platform
try:
    import fitz
except Exception:
    fitz = None
try:
    from PIL import Image as PILImage, ImageDraw, ImageFont
except Exception:
    PILImage = ImageDraw = ImageFont = None
try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception as exc:
    raise RuntimeError('پشتیبانی راست‌به‌چپ فارسی نصب نشده است؛ arabic-reshaper و python-bidi لازم هستند.') from exc

def shape_fa(value):
    value = str(value or '')
    if not value:
        return value
    return get_display(arabic_reshaper.reshape(value))

TITLE = 'بانک جامع ضوابط سازه ایران'
VERSION = '0.8.1-Android'
ROOT = os.path.dirname(os.path.abspath(__file__))
DB_BUNDLED = os.path.join(ROOT,'assets','data','structural_codes.db')
FONT = os.path.join(ROOT,'assets','fonts','NotoSansArabic-Regular.ttf')
CATEGORIES = ['ستون','تیر','سقف','فونداسیون','دیوار برشی','دیوار حائل','مهاربند','عمومی سازه']
MATERIALS = ['بتن','فولاد - BOX','فولاد - IPE','فولاد - تیرورق','فولاد','عمومی']
DUCTILITY = ['معمولی','متوسط','ویژه']
SLABS = ['تیرچه بلوک','تیرچه کرومیت','دال بتنی','عرشه فولادی','کوبیاکس','وافل یک‌طرفه','وافل دوطرفه']
FOUNDATIONS = ['گسترده','نواری','منفرد']

class FLabel(Label):
    def __init__(self, **kw):
        kw.setdefault('font_name', FONT if os.path.isfile(FONT) else 'Roboto')
        kw.setdefault('halign','right'); kw.setdefault('valign','middle')
        super().__init__(**kw)
        self.bind(size=self._fit)
    def _fit(self,*_): self.text_size=(self.width-dp(8),None)

class FButton(Button):
    def __init__(self, **kw):
        kw.setdefault('font_name', FONT if os.path.isfile(FONT) else 'Roboto')
        kw.setdefault('font_size','14sp'); kw.setdefault('size_hint_y',None); kw.setdefault('height',dp(44))
        super().__init__(**kw)

class FInput(TextInput):
    def __init__(self, **kw):
        kw.setdefault('font_name', FONT if os.path.isfile(FONT) else 'Roboto')
        kw.setdefault('font_size','14sp'); kw.setdefault('halign','right')
        super().__init__(**kw)

class FSpinner(Spinner):
    """Show correctly shaped Persian choices while preserving original database values."""
    def __init__(self, **kw):
        raw_values = list(kw.get('values', []))
        raw_text = str(kw.get('text', '') or '')
        self._raw_values = raw_values
        self._display_to_raw = {shape_fa(str(v)): str(v) for v in raw_values}
        self._display_to_raw[shape_fa(raw_text)] = raw_text
        kw['values'] = [shape_fa(str(v)) for v in raw_values]
        kw['text'] = shape_fa(raw_text)
        kw.setdefault('font_name', FONT if os.path.isfile(FONT) else 'Roboto')
        super().__init__(**kw)

    @property
    def raw_text(self):
        return self._display_to_raw.get(self.text, self.text)

    @raw_text.setter
    def raw_text(self, value):
        value = str(value or '')
        self._display_to_raw[shape_fa(value)] = value
        self.text = shape_fa(value)

    def set_raw_values(self, values):
        self._raw_values = [str(v) for v in (values or [])]
        self._display_to_raw.update({shape_fa(v): v for v in self._raw_values})
        self.values = [shape_fa(v) for v in self._raw_values]

class DrawSurface(Widget):
    """Touch surface for PDF/image annotation previews; stores normalized strokes."""
    def __init__(self, callback=None, **kw):
        super().__init__(**kw); self.callback=callback; self.points=[]; self.active=False; self.preview=None
    def on_touch_down(self,t):
        if self.collide_point(*t.pos):
            self.active=True; self.points=[t.pos]; self.canvas.add(Color(0.85,0.08,0.08,0.9)); self.preview=Line(points=[t.x,t.y,t.x,t.y],width=2); self.canvas.add(self.preview); return True
        return super().on_touch_down(t)
    def on_touch_move(self,t):
        if self.active:
            self.points.append(t.pos)
            if self.preview:self.preview.points=[v for pt in self.points for v in pt]
            return True
        return super().on_touch_move(t)
    def on_touch_up(self,t):
        if self.active:
            self.active=False
            if self.callback:self.callback(self.points)
            self.preview=None;return True
        return super().on_touch_up(t)

class StructuralAndroidApp(App):
    status_text=StringProperty('آماده')
    categories=CATEGORIES
    def build(self):
        self.title=TITLE
        self.data_dir=self.user_data_dir
        os.makedirs(self.data_dir,exist_ok=True)
        self.db_path=os.path.join(self.data_dir,'structural_codes.db')
        if not os.path.exists(self.db_path): shutil.copy2(DB_BUNDLED,self.db_path)
        self.backup_dir=os.path.join(self.data_dir,'backups'); os.makedirs(self.backup_dir,exist_ok=True)
        self.image_dir=os.path.join(self.data_dir,'rule_images'); os.makedirs(self.image_dir,exist_ok=True)
        self.annot_dir=os.path.join(self.data_dir,'annotated_pdfs'); os.makedirs(self.annot_dir,exist_ok=True)
        self.conn=sqlite3.connect(self.db_path); self.conn.row_factory=sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.selected_id=None; self.edit_id=0; self.pdf_doc=None; self.pdf_meta=None; self.pdf_path=None
        self.preferences=self._load_json('user_preferences.json',{})
        self.label_styles=self.preferences.get('label_styles',{})
        self.options={'category':self.preferences.get('options',{}).get('category',CATEGORIES[:]),'material':self.preferences.get('options',{}).get('material',MATERIALS[:]),'ductility':self.preferences.get('options',{}).get('ductility',DUCTILITY[:]),'subtype':self.preferences.get('options',{}).get('subtype',SLABS+FOUNDATIONS)}
        self.page_mappings=self._load_json('page_mappings.json',{})
        reg=self._load_json('document_registry.json',[])
        self.documents=reg.get('documents',[]) if isinstance(reg,dict) else reg
        self._build_home(); self.refresh_rules()
        return self.root
    def _load_json(self,name,default):
        personal=os.path.join(self.data_dir,name);bundled=os.path.join(ROOT,'assets','data',name)
        for p in (personal,bundled):
            try:
                if os.path.isfile(p):
                    with open(p,encoding='utf-8') as f:return json.load(f)
            except Exception:pass
        return default
    def _label(self,text,**kw): return FLabel(text=shape_fa(text),**kw)
    def _button(self,text,fn,**kw):
        b=FButton(text=shape_fa(text),**kw); b.bind(on_release=lambda *_:fn()); return b
    def _build_home(self):
        root=BoxLayout(orientation='vertical',spacing=dp(4),padding=dp(6))
        with root.canvas.before:
            Color(.93,.95,.97,1); self.bg=Rectangle(pos=root.pos,size=root.size)
        root.bind(pos=lambda w,v:setattr(self.bg,'pos',v),size=lambda w,v:setattr(self.bg,'size',v))
        head=BoxLayout(size_hint_y=None,height=dp(58),padding=(dp(8),dp(4)))
        head.add_widget(self._label(TITLE+'\nنسخه اندروید '+VERSION,color=(1,1,1,1),font_size='16sp',bold=True))
        with head.canvas.before: Color(.07,.18,.27,1); self.headrect=Rectangle(pos=head.pos,size=head.size)
        head.bind(pos=lambda w,v:setattr(self.headrect,'pos',v),size=lambda w,v:setattr(self.headrect,'size',v)); root.add_widget(head)
        searchrow=BoxLayout(size_hint_y=None,height=dp(44),spacing=dp(4))
        self.search=FInput(hint_text='جست‌وجو در عنوان، شرح، مقدار، بند و منبع',multiline=False)
        self.search.bind(text=lambda *_:self.refresh_rules()); searchrow.add_widget(self.search)
        self.cat=FSpinner(text='همه گروه‌ها',values=['همه گروه‌ها']+self.options['category'],size_hint_x=.42,font_name=FONT)
        self.cat.bind(text=lambda *_:self.refresh_rules()); searchrow.add_widget(self.cat); root.add_widget(searchrow)
        filt=GridLayout(cols=3,size_hint_y=None,height=dp(42),spacing=dp(3))
        self.mat=FSpinner(text='همه مصالح',values=['همه مصالح']+self.options['material'],font_name=FONT)
        self.duct=FSpinner(text='همه شکل‌پذیری',values=['همه شکل‌پذیری']+self.options['ductility'],font_name=FONT)
        self.sub=FSpinner(text='همه انواع',values=['همه انواع']+self.options['subtype'],font_name=FONT)
        for w in (self.mat,self.duct,self.sub): w.bind(text=lambda *_:self.refresh_rules()); filt.add_widget(w)
        root.add_widget(filt)
        actions=GridLayout(cols=3,size_hint_y=None,height=dp(138),spacing=dp(4))
        for t,fn in [('افزودن ضابطه',self.new_rule),('ویرایش ضابطه',self.edit_selected),('حذف ضابطه',self.delete_selected),('اسناد آیین‌نامه‌ای',self.codes_info),('پشتیبان‌گیری / بازیابی',self.backup_info),('تنظیمات و فهرست‌ها',self.settings_dialog),('خروجی و چاپ PDF',self.print_dialog),('تنظیم تطبیق صفحات',self.page_mapping_dialog),('فهرست کامل',self.clear_filters)]: actions.add_widget(self._button(t,fn,background_color=(.12,.34,.46,1),color=(1,1,1,1),font_size='12sp'))
        root.add_widget(actions)
        self.scroll=ScrollView(do_scroll_x=False); self.listbox=GridLayout(cols=1,spacing=dp(4),padding=dp(3),size_hint_y=None); self.listbox.bind(minimum_height=self.listbox.setter('height')); self.scroll.add_widget(self.listbox); root.add_widget(self.scroll)
        self.status=FLabel(text='',size_hint_y=None,height=dp(30),font_size='11sp',color=(.12,.2,.26,1)); root.add_widget(self.status)
        self.root=root
    def clear_filters(self):
        self.search.text=''; self.cat.raw_text='همه گروه‌ها'; self.mat.raw_text='همه مصالح'; self.duct.raw_text='همه شکل‌پذیری'; self.sub.raw_text='همه انواع'; self.refresh_rules()
    def refresh_rules(self):
        if not hasattr(self,'listbox'):return
        self.listbox.clear_widgets(); sql='SELECT * FROM rules WHERE 1=1'; args=[]
        if self.cat.raw_text!='همه گروه‌ها':sql+=' AND category=?';args.append(self.cat.raw_text)
        if self.mat.raw_text!='همه مصالح':sql+=' AND material=?';args.append(self.mat.raw_text)
        if self.duct.raw_text!='همه شکل‌پذیری':sql+=' AND ductility=?';args.append(self.duct.raw_text)
        if self.sub.raw_text!='همه انواع':sql+=' AND subtype=?';args.append(self.sub.raw_text)
        q=self.search.text.strip()
        if q:
            sql+=' AND (title LIKE ? OR description LIKE ? OR value_text LIKE ? OR conditions LIKE ? OR source LIKE ? OR clause LIKE ?)';args += ['%'+q+'%']*6
        sql+=' ORDER BY category,title,id'
        rows=self.conn.execute(sql,args).fetchall()
        for n,r in enumerate(rows,1):
            b=self._button(f'{n}. {r["title"]}\n{r["category"]} | {r["material"]} | بند {r["clause"] or "—"}',lambda rid=r['id']:self.show_rule(rid),height=dp(62),background_color=(.99,.99,.99,1),color=(.08,.17,.23,1),halign='right')
            self.listbox.add_widget(b)
        self.status.text=shape_fa(f'نمایش {len(rows)} ضابطه از {self.conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0]} رکورد')
    def _popup(self,title,content,hs=.88):
        p=Popup(title=shape_fa(title),content=content,size_hint=(.97,hs),auto_dismiss=True);p.open();return p
    def show_rule(self,rid):
        self.selected_id=rid;r=self.conn.execute('SELECT * FROM rules WHERE id=?',(rid,)).fetchone()
        if not r:return
        box=BoxLayout(orientation='vertical',spacing=dp(5),padding=dp(8)); sc=ScrollView(); grid=GridLayout(cols=1,spacing=dp(6),size_hint_y=None,padding=dp(4));grid.bind(minimum_height=grid.setter('height'))
        illustration=self._illustration_file(r['category'],r['material'])
        if illustration and os.path.isfile(illustration):grid.add_widget(Image(source=illustration,size_hint_y=None,height=dp(170),allow_stretch=True,keep_ratio=True))
        for key in ('image_path','image_path2'):
            rel=r[key] or '';src=rel if os.path.isabs(rel) else os.path.join(ROOT,rel)
            if rel and os.path.isfile(src):grid.add_widget(Image(source=src,size_hint_y=None,height=dp(170),allow_stretch=True,keep_ratio=True))
        fields=[('عنوان',r['title']),('گروه',r['category']),('مصالح',r['material']),('نوع',r['subtype']),('شکل‌پذیری',r['ductility']),('شرح ضابطه',r['description']),('مقدار / رابطه',r['value_text']),('شرایط و استثناها',r['conditions']),('منبع',r['source']),('ویرایش',r['edition']),('بند',r['clause']),('صفحه چاپی',r['page']),('وضعیت',r['status'])]
        for k,v in fields:grid.add_widget(self._label(f'{k}: {v or "—"}',size_hint_y=None,height=dp(52),color=(.1,.15,.2,1)))
        sc.add_widget(grid);box.add_widget(sc)
        row=GridLayout(cols=3,size_hint_y=None,height=dp(100),spacing=dp(4))
        for t,fn in [('ویرایش',self.edit_selected),('حذف',self.delete_selected),('بند آیین‌نامه',self.open_reference_info),('تصاویر و ویرایشگر',self.images_dialog),('گزارش PDF',lambda:self.export_rules_pdf(True)),('بستن',lambda:pop.dismiss())]:row.add_widget(self._button(t,fn,font_size='12sp'))
        box.add_widget(row);pop=self._popup('جزئیات ضابطه',box,.92)
    def _style_for(self,key):
        return self.label_styles.get(key,{'family':'NotoSansArabic','size':12,'color':'#263746','bold':True})
    def _font_for_style(self,st):
        return FONT if st.get('family','NotoSansArabic')=='NotoSansArabic' and os.path.isfile(FONT) else 'Roboto'
    def _field(self,box,label,value='',height=dp(44),multiline=False,key=None):
        key=key or label;st=self._style_for(key);head=BoxLayout(size_hint_y=None,height=dp(28),spacing=dp(3))
        head.add_widget(FLabel(text=shape_fa(label),font_name=self._font_for_style(st),font_size=f"{st.get('size',12)}sp",bold=st.get('bold',True),color=st.get('color','#263746')))
        head.add_widget(self._button('A',lambda:self._style_dialog(key),size_hint_x=None,width=dp(38),font_size='11sp'))
        box.add_widget(head)
        w=FInput(text=str(value or ''),multiline=multiline,size_hint_y=None,height=height,font_name=self._font_for_style(st),font_size=f"{st.get('size',12)}sp")
        box.add_widget(w)
        if key=='value_text':box.add_widget(self._button('Ω  ∑  √  π  θ  α  β  Δ',lambda:self._math_palette(w),size_hint_y=None,height=dp(34),font_size='11sp'))
        return w
    def _style_dialog(self,key):
        st=self._style_for(key);box=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(5))
        size=FInput(text=str(st.get('size',12)),hint_text='اندازه قلم (۸ تا ۲۴)',multiline=False,size_hint_y=None,height=dp(42));family=FSpinner(text=st.get('family','NotoSansArabic'),values=['NotoSansArabic','Roboto'],size_hint_y=None,height=dp(42),font_name=FONT);weight=FSpinner(text='ضخیم' if st.get('bold',True) else 'معمولی',values=['ضخیم','معمولی'],size_hint_y=None,height=dp(42),font_name=FONT)
        colors={'ذغالی':'#263746','آبی تیره':'#17324d','آبی':'#176b87','سبز':'#386641','قرمز':'#a33a3a','بنفش':'#5b568e','مشکی':'#000000'};color=FSpinner(text=next((n for n,v in colors.items() if v==st.get('color','#263746')),'ذغالی'),values=list(colors),size_hint_y=None,height=dp(42),font_name=FONT)
        for w in (self._label('اندازه قلم'),size,self._label('قلم'),family,self._label('وزن قلم'),weight,self._label('رنگ'),color):box.add_widget(w)
        def save():
            try:n=max(8,min(24,int(size.text)))
            except:return self.notice('اندازه قلم باید بین ۸ تا ۲۴ باشد.')
            self.label_styles[key]={'family':family.raw_text,'size':n,'bold':weight.raw_text=='ضخیم','color':colors[color.raw_text]};self.preferences['label_styles']=self.label_styles
            with open(os.path.join(self.data_dir,'user_preferences.json'),'w',encoding='utf-8') as f:json.dump(self.preferences,f,ensure_ascii=False,indent=2)
            p.dismiss();self.notice('تنظیم قلم ذخیره شد. فرم را دوباره باز کنید تا روی فیلدها اعمال شود.')
        box.add_widget(self._button('ذخیره تنظیم قلم',save));p=self._popup('تنظیمات قلم: '+key,box,.82)
    def _math_palette(self,target):
        symbols=['±','×','÷','≤','≥','≈','≠','∑','∫','√','π','θ','α','β','γ','Δ','∞','ρ','σ','φ','λ','μ','ε','ν','ω','°','²','³','′','″']
        box=GridLayout(cols=5,spacing=dp(4),padding=dp(6))
        for sym in symbols:box.add_widget(self._button(sym,lambda v=sym: (target.insert_text(v),p.dismiss()),font_size='16sp'))
        p=self._popup('نمادها و روابط مهندسی',box,.7)
    def new_rule(self): self.edit_id=0;self._edit_form(None)
    def edit_selected(self):
        if not self.selected_id:return self.notice('ابتدا یک ضابطه را انتخاب کنید.')
        r=self.conn.execute('SELECT * FROM rules WHERE id=?',(self.selected_id,)).fetchone()
        if r:self.edit_id=self.selected_id;self._edit_form(r)
    def _materials_for(self,category):
        base={'ستون':['بتن','فولاد - BOX','فولاد - IPE'],'تیر':['بتن','فولاد - IPE','فولاد - تیرورق'],'سقف':['عمومی'],'فونداسیون':['بتن'],'دیوار برشی':['بتن','فولاد'],'دیوار حائل':['بتن','فولاد'],'مهاربند':['فولاد'],'عمومی سازه':['عمومی']}
        return self.preferences.get('options',{}).get('material@'+category,base.get(category,self.options['material']))
    def _ductility_for(self,category):
        if category=='ستون':base=['متوسط','ویژه']
        elif category in ('تیر','دیوار برشی','دیوار حائل','مهاربند'):base=['معمولی','متوسط','ویژه']
        else:base=[]
        return self.preferences.get('options',{}).get('ductility@'+category,base)
    def _subtypes_for(self,category):
        if category=='سقف':base=SLABS
        elif category=='فونداسیون':base=FOUNDATIONS
        else:base=[]
        return self.preferences.get('options',{}).get('subtype@'+category,base)
    def _edit_form(self,r):
        box=BoxLayout(orientation='vertical',spacing=dp(4),padding=dp(8));sc=ScrollView();form=GridLayout(cols=1,spacing=dp(3),size_hint_y=None);form.bind(minimum_height=form.setter('height'));sc.add_widget(form);box.add_widget(sc)
        self.form={}; vals={'category':r['category'] if r else CATEGORIES[0],'material':r['material'] if r else 'بتن','title':r['title'] if r else '', 'description':r['description'] if r else '', 'value_text':r['value_text'] if r else '', 'conditions':r['conditions'] if r else '', 'source':r['source'] if r else '', 'edition':r['edition'] if r else '', 'clause':r['clause'] if r else '', 'page':r['page'] if r else '', 'status':r['status'] if r else 'نیازمند تطبیق با منبع رسمی','ductility':r['ductility'] if r else '', 'subtype':r['subtype'] if r else ''}
        for key,label in [('category','گروه'),('material','مصالح'),('title','عنوان ضابطه *'),('description','شرح'),('value_text','مقدار / رابطه'),('conditions','شرایط و استثناها'),('source','منبع آیین‌نامه'),('edition','ویرایش'),('clause','شماره بند'),('page','صفحه چاپی'),('status','وضعیت'),('ductility','شکل‌پذیری'),('subtype','نوع')]:
            if key in ('category','material','ductility','subtype','source'):
                st=self._style_for(key);head=BoxLayout(size_hint_y=None,height=dp(28));head.add_widget(FLabel(text=shape_fa(label),font_name=self._font_for_style(st),font_size=f"{st.get('size',12)}sp",bold=st.get('bold',True),color=st.get('color','#263746')));head.add_widget(self._button('A',lambda k=key:self._style_dialog(k),size_hint_x=None,width=dp(38)));form.add_widget(head)
                catnow=vals['category']
                if key=='category':options=self.options['category'];default=vals[key] or options[0]
                elif key=='material':options=self._materials_for(catnow);default=vals[key] or (options[0] if options else '')
                elif key=='ductility':options=['']+self._ductility_for(catnow);default=vals[key] or ''
                elif key=='subtype':options=['']+self._subtypes_for(catnow);default=vals[key] or ''
                else:
                    options=[d.get('label','') for d in self.documents]+['سایر'];default=self.canonical_source(vals[key]) if vals[key] else 'سایر';default=default if default in options else 'سایر'
                w=FSpinner(text=default,values=options,size_hint_y=None,height=dp(44),font_name=self._font_for_style(st))
                form.add_widget(w)
            else:w=self._field(form,label,vals[key],dp(78) if key in ('description','value_text','conditions','status') else dp(44),key in ('description','value_text','conditions','status'),key)
            self.form[key]=w
        def update_category_options(*_):
            cat=self.form['category'].raw_text
            for key,options in [('material',self._materials_for(cat)),('ductility',['']+self._ductility_for(cat)),('subtype',['']+self._subtypes_for(cat))]:
                widget=self.form[key];widget.set_raw_values(options)
                if widget.raw_text not in options:widget.raw_text=options[0] if options else ''
        self.form['category'].bind(text=update_category_options)
        row=GridLayout(cols=2,size_hint_y=None,height=dp(48),spacing=dp(4));row.add_widget(self._button('ذخیره',self.save_rule));row.add_widget(self._button('انصراف',lambda:pop.dismiss()));box.add_widget(row)
        pop=self._popup('افزودن / ویرایش ضابطه',box,.94)
        self.edit_popup=pop
    def save_rule(self):
        v={k:(w.raw_text if isinstance(w,FSpinner) else w.text.strip()) for k,w in self.form.items()};
        if not v['title']:return self.notice('عنوان ضابطه الزامی است.')
        cols=['category','material','title','description','value_text','conditions','source','edition','clause','page','status','ductility','subtype','updated']
        vals=[v[k] for k in cols[:-1]]+[datetime.now().isoformat(timespec='seconds')]
        if self.edit_id:
            self.conn.execute('UPDATE rules SET '+','.join(k+'=?' for k in cols)+' WHERE id=?',vals+[self.edit_id])
        else:self.conn.execute('INSERT INTO rules('+','.join(cols)+') VALUES('+','.join('?' for _ in cols)+')',vals)
        self.conn.commit();rid=self.edit_id or self.conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        if hasattr(self,'edit_popup'):self.edit_popup.dismiss()
        self.refresh_rules();self.show_rule(rid)
    def delete_selected(self):
        if not self.selected_id:return self.notice('ابتدا یک ضابطه را انتخاب کنید.')
        box=BoxLayout(orientation='vertical',padding=dp(10),spacing=dp(10));box.add_widget(self._label('از حذف این ضابطه مطمئن هستید؟'))
        row=GridLayout(cols=2,size_hint_y=None,height=dp(46));p=Popup(title='تأیید حذف',content=box,size_hint=(.8,.3));row.add_widget(self._button('حذف',lambda:(self.conn.execute('DELETE FROM rules WHERE id=?',(self.selected_id,)),self.conn.commit(),p.dismiss(),self.refresh_rules())));row.add_widget(self._button('انصراف',p.dismiss));box.add_widget(row);p.open()
    def notice(self,msg):
        b=BoxLayout(orientation='vertical',padding=dp(10));b.add_widget(self._label(msg));b.add_widget(self._button('بستن',lambda:p.dismiss()));p=self._popup('پیام',b,.38)
    def clear_selection(self):self.selected_id=None
    def canonical_source(self,value):
        trans=str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')
        v=' '.join((value or '').replace('ي','ی').replace('ك','ک').translate(trans).replace('‌',' ').split())
        labels=[' '.join(d.get('label','').replace('ي','ی').replace('ك','ک').translate(trans).replace('‌',' ').split()) for d in self.documents]
        for raw,norm in zip(self.documents,labels):
            if v==norm:return raw.get('label','')
        if 'پیوست ششم' in v:return 'پیوست ششم استاندارد ۲۸۰۰'
        if 'پیوست انتظامی' in v or 'پیوست مبحث چهارم' in v:return 'مبحث ۴ - پیوست انتظامی'
        if 'استاندارد' in v and '2800' in v:return 'استاندارد ۲۸۰۰، ویرایش پنجم'
        # Longest contained label wins, preventing the 2800 appendix from matching the main standard.
        matches=[(len(n),raw.get('label','')) for raw,n in zip(self.documents,labels) if n and (v in n or n in v)]
        if matches:return max(matches)[1]
        words={'ششم':'مبحث 6 مقررات ملی ساختمان','هفتم':'مبحث 7 مقررات ملی ساختمان','هشتم':'مبحث 8 مقررات ملی ساختمان','نهم':'مبحث 9 مقررات ملی ساختمان','دهم':'مبحث 10 مقررات ملی ساختمان'}
        for word,label in words.items():
            if word in v:return label
        return value or 'سایر'
    def _doc_for_source(self,source):
        canonical=self.canonical_source(source)
        for d in self.documents:
            if d.get('label')==canonical or canonical in d.get('label','') or d.get('label','') in canonical:return d
        return None
    def open_reference_info(self):
        if not self.selected_id:return self.notice('ابتدا ضابطه را انتخاب کنید.')
        r=self.conn.execute('SELECT source,clause,page FROM rules WHERE id=?',(self.selected_id,)).fetchone();source=self.canonical_source(r['source']);doc=self._doc_for_source(source)
        if not doc:return self.notice('سند متناظر با منبع این ضابطه پیدا نشد.')
        try:n=int(''.join(ch for ch in str(r['page']) if ch.isdigit()))
        except:n=1
        pdf_page=n+int(self.page_mappings.get(doc['label'],0))
        self.open_pdf_document(doc,pdf_page)
    def codes_info(self):
        box=BoxLayout(orientation='vertical',padding=dp(5));sc=ScrollView();lst=GridLayout(cols=1,spacing=dp(3),size_hint_y=None);lst.bind(minimum_height=lst.setter('height'))
        for d in self.documents:
            exists=os.path.isfile(os.path.join(ROOT,'assets','codes',d['file']))
            lst.add_widget(self._button(f"{d['label']} | {d['pages']} صفحه | اختلاف {self.page_mappings.get(d['label'],0)} | {'آماده' if exists else 'مفقود'}",lambda doc=d:self.open_pdf_document(doc,int(self.page_mappings.get(doc['label'],0))+1),height=dp(58),font_size='11sp'))
        sc.add_widget(lst);box.add_widget(sc);box.add_widget(self._button('بستن',lambda:p.dismiss()));p=self._popup('کتابخانه ۳۳ سند آیین‌نامه‌ای',box,.94)
    def _native_pdf_open(self,path):
        from jnius import autoclass
        File=autoclass('java.io.File');PFD=autoclass('android.os.ParcelFileDescriptor');PdfRenderer=autoclass('android.graphics.pdf.PdfRenderer')
        self.pdf_native_pfd=PFD.open(File(path),PFD.MODE_READ_ONLY);self.pdf_native=PdfRenderer(self.pdf_native_pfd);self.pdf_page_count=int(self.pdf_native.getPageCount());self.pdf_native_annotations={};self.pdf_native_undo=[]
    def _native_render_bitmap(self,renderer,index,scale=1.0):
        from jnius import autoclass
        Bitmap=autoclass('android.graphics.Bitmap');Config=autoclass('android.graphics.Bitmap$Config')
        page=renderer.openPage(int(index));w=max(1,int(page.getWidth()*scale));h=max(1,int(page.getHeight()*scale));bitmap=Bitmap.createBitmap(w,h,Config.ARGB_8888)
        page.render(bitmap,None,None,1);page.close();return bitmap
    def _native_bitmap_png(self,bitmap):
        from jnius import autoclass
        Stream=autoclass('java.io.ByteArrayOutputStream');Bitmap=autoclass('android.graphics.Bitmap');stream=Stream();bitmap.compress(Bitmap.CompressFormat.PNG,100,stream);data=bytes(stream.toByteArray());stream.close();return data
    def _native_save_pdf(self):
        from jnius import autoclass
        FileOutputStream=autoclass('java.io.FileOutputStream');PdfDocument=autoclass('android.graphics.pdf.PdfDocument');Bitmap=autoclass('android.graphics.Bitmap');Paint=autoclass('android.graphics.Paint');PaintStyle=autoclass('android.graphics.Paint$Style');PaintAlign=autoclass('android.graphics.Paint$Align');Path=autoclass('android.graphics.Path');RectF=autoclass('android.graphics.RectF');Typeface=autoclass('android.graphics.Typeface')
        out=PdfDocument();paint=Paint();paint.setAntiAlias(True);font=Typeface.createFromFile(FONT) if os.path.isfile(FONT) else Typeface.DEFAULT
        for i in range(self.pdf_page_count):
            bmp=self._native_render_bitmap(self.pdf_native,i,1.0);w=int(bmp.getWidth());h=int(bmp.getHeight());PageInfoBuilder=autoclass('android.graphics.pdf.PdfDocument$PageInfo$Builder');info=PageInfoBuilder(w,h,i+1).create();pg=out.startPage(info);canvas=pg.getCanvas();canvas.drawBitmap(bmp,0,0,paint)
            for ann in self.pdf_native_annotations.get(i+1,[]):
                tool=ann.get('tool');color=ann.get('color',(1,0,0));argb=(255<<24)|(int(color[0]*255)<<16)|(int(color[1]*255)<<8)|int(color[2]*255);paint.setColor(argb);paint.setStrokeWidth(max(2,w/600));paint.setStyle(PaintStyle.STROKE)
                pts=ann.get('points',[])
                if tool=='highlight':
                    paint.setColor((90<<24)|(255<<16)|(220<<8)|0);paint.setStyle(PaintStyle.FILL);canvas.drawRect(RectF(ann['x0']*w,ann['y0']*h,ann['x1']*w,ann['y1']*h),paint);paint.setStyle(PaintStyle.STROKE)
                elif tool=='box':canvas.drawRect(RectF(ann['x0']*w,ann['y0']*h,ann['x1']*w,ann['y1']*h),paint)
                elif tool=='line':canvas.drawLine(ann['x0']*w,ann['y0']*h,ann['x1']*w,ann['y1']*h,paint)
                elif tool=='freehand' and pts:
                    path=Path();path.moveTo(pts[0][0]*w,pts[0][1]*h)
                    for x,y in pts[1:]:path.lineTo(x*w,y*h)
                    canvas.drawPath(path,paint)
                elif tool=='text':
                    paint.setStyle(PaintStyle.FILL);paint.setTypeface(font);paint.setTextSize(max(16,w/35));paint.setTextAlign(PaintAlign.RIGHT);canvas.drawText(shape_fa(ann.get('text','')),ann['x0']*w,ann['y0']*h,paint);paint.setStyle(PaintStyle.STROKE)
            out.finishPage(pg);bmp.recycle()
        target=os.path.join(self.annot_dir,os.path.basename(self.pdf_path).rsplit('.',1)[0]+'_annotated.pdf');fos=FileOutputStream(target);out.writeTo(fos);fos.flush();fos.close();out.close();return target
    def _saf_save_from_file(self,path,mime,filename,callback=None):
        if platform!='android':return self.notice('ذخیره فایل در حافظه عمومی به انتخاب‌گر اندروید نیاز دارد.')
        try:
            from jnius import autoclass
            from android import activity
            Intent=autoclass('android.content.Intent');intent=Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType(mime);intent.putExtra(Intent.EXTRA_TITLE,filename)
            def result(req,res,data):
                if req!=7103:return
                try:activity.unbind(on_activity_result=result)
                except:pass
                if res==-1 and data:
                    uri=data.getData();ctx=autoclass('org.kivy.android.PythonActivity').mActivity;out=ctx.getContentResolver().openOutputStream(uri)
                    with open(path,'rb') as src:
                        while True:
                            chunk=src.read(65536)
                            if not chunk:break
                            out.write(chunk)
                    out.flush();out.close()
                    if callback:callback()
                    else:self.notice('فایل ذخیره شد.')
            activity.bind(on_activity_result=result);activity.startActivityForResult(intent,7103)
        except Exception as e:self.notice('ذخیره فایل ناموفق: '+str(e))
    def _native_report_pdf(self,selected_only=False):
        from jnius import autoclass
        FileOutputStream=autoclass('java.io.FileOutputStream');PdfDocument=autoclass('android.graphics.pdf.PdfDocument');Bitmap=autoclass('android.graphics.Bitmap');BitmapFactory=autoclass('android.graphics.BitmapFactory');Paint=autoclass('android.graphics.Paint');Style=autoclass('android.graphics.Paint$Style');Align=autoclass('android.graphics.Paint$Align');Typeface=autoclass('android.graphics.Typeface');Rect=autoclass('android.graphics.Rect');RectF=autoclass('android.graphics.RectF');Color=autoclass('android.graphics.Color')
        pdf=PdfDocument();rows=self.conn.execute('SELECT * FROM rules WHERE id=?',(self.selected_id,)).fetchall() if selected_only and self.selected_id else self.conn.execute('SELECT * FROM rules ORDER BY category,material,title').fetchall();font=Typeface.createFromFile(FONT) if os.path.isfile(FONT) else Typeface.DEFAULT;renderer_cache={}
        def paint(size,color=Color.BLACK,bold=False,align='RIGHT'):
            p=Paint();p.setAntiAlias(True);p.setColor(color);p.setTextSize(size);p.setTypeface(font);p.setTextAlign(Align.RIGHT if align=='RIGHT' else Align.LEFT);return p
        def draw_text(canvas,text,x,y,p):canvas.drawText(shape_fa(str(text or '—')),float(x),float(y),p)
        for idx,r in enumerate(rows,1):
            PageInfoBuilder=autoclass('android.graphics.pdf.PdfDocument$PageInfo$Builder');info=PageInfoBuilder(595,842,idx).create();page=pdf.startPage(info);c=page.getCanvas();c.drawColor(Color.WHITE)
            p=paint(18,Color.WHITE);p.setStyle(Style.FILL);c.drawRect(0,0,595,68,paint(1,Color.rgb(20,48,70)));draw_text(c,TITLE,565,42,p)
            draw_text(c,f'{idx} / {len(rows)}',560,88,paint(9,Color.GRAY));y=120
            fields=[('عنوان ضابطه',r['title']),('گروه / مصالح / نوع',f"{r['category']} / {r['material']} / {r['subtype'] or '—'}"),('شکل‌پذیری',r['ductility']),('شرح ضابطه',r['description']),('مقدار / رابطه',r['value_text']),('شرایط و استثناها',r['conditions']),('منبع',r['source']),('بند',r['clause']),('صفحه چاپی',r['page']),('ویرایش',r['edition']),('وضعیت',r['status'])]
            ptxt=paint(9,Color.rgb(30,45,55));
            for label,value in fields:
                txt=f'{label}: {value or "—"}';max_chars=88;parts=[txt[i:i+max_chars] for i in range(0,len(txt),max_chars)] or ['—']
                for part in parts:draw_text(c,part,565,y,ptxt);y+=13
                y+=3
            # Draw schematic / user image and reference page in the lower report area.
            y=max(500,min(555,y));draw_text(c,'تصویر ضابطه و صفحه مرجع آیین‌نامه',565,y,paint(10,Color.rgb(30,65,85)));y+=12
            paths=[]
            for key in ('image_path','image_path2'):
                rel=r[key] or '';src=rel if os.path.isabs(rel) else os.path.join(ROOT,rel)
                if rel and os.path.isfile(src):paths.append(src)
            if not paths:
                src=self._illustration_file(r['category'],r['material'])
                if os.path.isfile(src):paths=[src]
            for j,path in enumerate(paths[:2]):
                bmp=BitmapFactory.decodeFile(path)
                if bmp: c.drawBitmap(bmp,None,RectF(25+j*145,y,165+j*145,735),paint(1));bmp.recycle()
            doc=self._doc_for_source(r['source']);page_text=str(r['page'] or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789'))
            if doc and page_text:
                try:
                    pnum=int(''.join(ch for ch in page_text if ch.isdigit()))+int(self.page_mappings.get(doc['label'],0));path=os.path.join(ROOT,'assets','codes',doc['file']);PFD=autoclass('android.os.ParcelFileDescriptor');PdfRenderer=autoclass('android.graphics.pdf.PdfRenderer')
                    if path not in renderer_cache:
                        fd=PFD.open(autoclass('java.io.File')(path),PFD.MODE_READ_ONLY);renderer_cache[path]=(PdfRenderer(fd),fd)
                    renderer,fd=renderer_cache[path]
                    if 1<=pnum<=renderer.getPageCount():
                        ref=self._native_render_bitmap(renderer,pnum-1,.55);c.drawBitmap(ref,None,RectF(335,y,570,735),paint(1));ref.recycle()
                except Exception:pass
            c.drawLine(25,790,570,790,paint(1,Color.LTGRAY));draw_text(c,'SmartStructuralReport Android 0.8.0',565,815,paint(8,Color.GRAY));pdf.finishPage(page)
        target=os.path.join(self.data_dir,'گزارش_کامل_ضوابط_سازه.pdf');fos=FileOutputStream(target);pdf.writeTo(fos);fos.flush();fos.close();pdf.close()
        for renderer,fd in renderer_cache.values():renderer.close();fd.close()
        return target
    def open_pdf_document(self,doc,page_number=1):
        path=os.path.join(ROOT,'assets','codes',doc['file'])
        if not os.path.isfile(path):return self.notice('فایل PDF پیدا نشد: '+doc['file'])
        try:
            self.pdf_path=path;self.pdf_meta=doc;self.pdf_page=max(1,int(page_number));self.pdf_zoom=1.0;self.pdf_tool='select';self.pdf_color=(1,0,0);self.pdf_undo=[];self.pdf_selected=None
            if fitz is not None:
                if self.pdf_doc:self.pdf_doc.close()
                self.pdf_doc=fitz.open(path);self.pdf_page=max(1,min(self.pdf_page,len(self.pdf_doc)));self.pdf_page_count=len(self.pdf_doc)
            elif platform=='android':
                if getattr(self,'pdf_native',None):self.pdf_native.close();self.pdf_native_pfd.close()
                self._native_pdf_open(path);self.pdf_page=max(1,min(self.pdf_page,self.pdf_page_count))
            else:return self.notice('موتور PDF در این سیستم در دسترس نیست.')
            self._pdf_popup()
        except Exception as e:self.notice('خطا در بازکردن PDF: '+str(e))
    def _pdf_popup(self):
        box=BoxLayout(orientation='vertical',spacing=dp(3),padding=dp(4));top=GridLayout(cols=4,size_hint_y=None,height=dp(44),spacing=dp(3))
        top.add_widget(self._button('قبل',lambda:self._pdf_move(-1)));top.add_widget(self._button('بعد',lambda:self._pdf_move(1)))
        self.pdf_page_input=FInput(text=str(self.pdf_page-int(self.page_mappings.get(self.pdf_meta['label'],0))),multiline=False,size_hint_x=.5);top.add_widget(self.pdf_page_input);top.add_widget(self._button('برو',self._pdf_go));box.add_widget(top)
        tools=GridLayout(cols=4,size_hint_y=None,height=dp(138),spacing=dp(3))
        for name,tool in [('انتخاب','select'),('هایلایت','highlight'),('کادر','box'),('خط آزاد','freehand'),('خط مستقیم','line'),('پاک‌کن','erase'),('متن','text'),('رنگ','color'),('بازگشت','undo')]:tools.add_widget(self._button(name,lambda t=tool:self._set_pdf_tool(t),font_size='11sp'))
        box.add_widget(tools)
        self.pdf_info=self._label('',size_hint_y=None,height=dp(26),font_size='11sp');box.add_widget(self.pdf_info)
        self.pdf_image=Image(allow_stretch=True,keep_ratio=True);self.pdf_surface=DrawSurface(callback=self._pdf_stroke)
        self.pdf_layer=FloatLayout(size_hint=(None,None));self.pdf_layer.add_widget(self.pdf_image);self.pdf_layer.add_widget(self.pdf_surface)
        sc=ScrollView(do_scroll_x=True,do_scroll_y=True);sc.add_widget(self.pdf_layer);box.add_widget(sc)
        row=GridLayout(cols=4,size_hint_y=None,height=dp(46),spacing=dp(3));row.add_widget(self._button('بزرگ‌نمایی +',lambda:self._pdf_zoom(1.2)));row.add_widget(self._button('کوچک‌نمایی −',lambda:self._pdf_zoom(.83)));row.add_widget(self._button('ذخیره PDF',self._pdf_save));row.add_widget(self._button('بستن',self._pdf_close));box.add_widget(row)
        self.pdf_popup=self._popup('نمایشگر و ویرایش PDF',box,.98);self._render_pdf()
    def _set_pdf_tool(self,t):
        if t=='color':return self._color_dialog('pdf')
        if t=='undo':
            if getattr(self,'pdf_undo',[]):
                raw=self.pdf_undo.pop();self.pdf_doc.close();self.pdf_doc=fitz.open(stream=raw,filetype='pdf');self._render_pdf()
            return
        self.pdf_tool=t
    def _pdf_move(self,d):
        off=int(self.page_mappings.get(self.pdf_meta['label'],0));self.pdf_page=max(off+1,min(self.pdf_page_count,self.pdf_page+d));self._render_pdf()
    def _pdf_go(self):
        try:n=int(self.pdf_page_input.text)
        except:return self.notice('شماره صفحه نامعتبر است.')
        off=int(self.page_mappings.get(self.pdf_meta['label'],0));pdf_n=n+off
        if 1<=pdf_n<=self.pdf_page_count:self.pdf_page=pdf_n;self._render_pdf()
        else:self.notice(f'شماره صفحه چاپی خارج از محدوده است؛ صفحه متناظر PDF برابر {pdf_n} خواهد بود.')
    def _pdf_zoom(self,f):self.pdf_zoom=max(.45,min(3,self.pdf_zoom*f));self._render_pdf()
    def _render_pdf(self):
        if fitz is not None:
            pg=self.pdf_doc.load_page(self.pdf_page-1);pix=pg.get_pixmap(matrix=fitz.Matrix(self.pdf_zoom*1.25,self.pdf_zoom*1.25),alpha=False);data=pix.tobytes('png');w,h=pix.width,pix.height
        else:
            bmp=self._native_render_bitmap(self.pdf_native,self.pdf_page-1,self.pdf_zoom*1.25);data=self._native_bitmap_png(bmp);w,h=int(bmp.getWidth()),int(bmp.getHeight());bmp.recycle()
        self.pdf_surface.canvas.clear();self.pdf_surface.points=[];self.pdf_surface.preview=None;self.pdf_image.texture=CoreImage(io.BytesIO(data),ext='png').texture;self.pdf_image.size=(w,h);self.pdf_image.size_hint=(None,None);self.pdf_image.pos=(0,0);self.pdf_surface.pos=(0,0);self.pdf_surface.size=(w,h);self.pdf_layer.size=(w,h);off=int(self.page_mappings.get(self.pdf_meta['label'],0));book_page=self.pdf_page-off
        if hasattr(self,'pdf_page_input'):self.pdf_page_input.text=str(book_page)
        self.pdf_info.text=shape_fa(f"{self.pdf_meta['label']} | صفحه کتاب {book_page} | صفحه PDF {self.pdf_page} از {self.pdf_page_count}")
    def _pdf_stroke(self,points):
        if fitz is None:
            if self.pdf_tool=='undo':
                if self.pdf_native_undo:self.pdf_native_annotations=self.pdf_native_undo.pop();self._render_pdf()
                return
            if not points:return
            ix,iy=self.pdf_image.pos;iw,ih=self.pdf_image.size
            def norm(pt):return (max(0,min(1,(pt[0]-ix)/max(iw,1))),max(0,min(1,1-(pt[1]-iy)/max(ih,1))))
            first=norm(points[0]);last=norm(points[-1]);annots=self.pdf_native_annotations.setdefault(self.pdf_page,[])
            if self.pdf_tool=='text':self.pdf_text_point=(first[0],first[1]);return self._text_dialog('pdf')
            if self.pdf_tool=='select':
                if getattr(self,'pdf_native_selected',None) is not None and len(points)>1:
                    snap=copy.deepcopy(self.pdf_native_annotations);self.pdf_native_undo.append(snap);a=self.pdf_native_selected;dx=last[0]-first[0];dy=last[1]-first[1];a['x0']=max(0,min(1,a['x0']+dx));a['x1']=max(0,min(1,a['x1']+dx));a['y0']=max(0,min(1,a['y0']+dy));a['y1']=max(0,min(1,a['y1']+dy));self._render_pdf()
                else:
                    self.pdf_native_selected=None
                    for a in annots:
                        if a.get('x0',0)<=first[0]<=a.get('x1',0) and a.get('y0',0)<=first[1]<=a.get('y1',0):self.pdf_native_selected=a;break
                    self.notice('نشانه انتخاب شد.' if self.pdf_native_selected else 'نشانه‌ای در این نقطه پیدا نشد.')
                return
            self.pdf_native_undo.append(copy.deepcopy(self.pdf_native_annotations))
            if self.pdf_tool=='erase':
                x0,x1=sorted((first[0],last[0]));y0,y1=sorted((first[1],last[1]));self.pdf_native_annotations[self.pdf_page]=[a for a in annots if not (a.get('x0',0)<=x1 and a.get('x1',0)>=x0 and a.get('y0',0)<=y1 and a.get('y1',0)>=y0)]
            else:
                tool=self.pdf_tool;item={'tool':tool,'x0':min(first[0],last[0]),'y0':min(first[1],last[1]),'x1':max(first[0],last[0]),'y1':max(first[1],last[1]),'color':self.pdf_color}
                if tool=='freehand':item['points']=[norm(pt) for pt in points]
                annots.append(item)
            self._render_pdf();return
        if self.pdf_tool=='undo':
            if self.pdf_undo:
                raw=self.pdf_undo.pop();self.pdf_doc.close();self.pdf_doc=fitz.open(stream=raw,filetype='pdf');self._render_pdf()
            return
        if self.pdf_tool=='text':
            self.pdf_text_point=points[0] if points else None;return self._text_dialog('pdf')
        if self.pdf_tool=='select':
            try:
                pg=self.pdf_doc.load_page(self.pdf_page-1);ix,iy=self.pdf_image.pos;iw,ih=self.pdf_image.size
                if not points:return
                a0,b0=points[0];px=max(0,min(1,(a0-ix)/max(iw,1)))*pg.rect.width;py=(1-max(0,min(1,(b0-iy)/max(ih,1))))*pg.rect.height
                if self.pdf_selected and len(points)>1:
                    a=self.pdf_selected;dx=(points[-1][0]-points[0][0])/max(iw,1)*pg.rect.width;dy=-(points[-1][1]-points[0][1])/max(ih,1)*pg.rect.height;self.pdf_undo.append(self.pdf_doc.tobytes());a.set_rect(a.rect+(dx,dy,dx,dy));a.update();self._render_pdf()
                else:
                    self.pdf_selected=None
                    for an in list(pg.annots() or []):
                        if an.rect.contains(fitz.Point(px,py)):self.pdf_selected=an;break
                    self.notice('نشانه انتخاب شد؛ برای جابه‌جایی روی آن بکشید.' if self.pdf_selected else 'نشانه‌ای در این نقطه پیدا نشد.')
            except Exception as e:self.notice('انتخاب/جابجایی ناموفق: '+str(e))
            return
        if len(points)<2:return
        # Convert touch positions from image widget to PDF coordinates.
        x0,y0=points[0];x1,y1=points[-1];ix,iy=self.pdf_image.pos;iw,ih=self.pdf_image.size
        if iw<=0 or ih<=0:return
        a=max(0,min(1,(x0-ix)/iw));b=max(0,min(1,(y0-iy)/ih));c=max(0,min(1,(x1-ix)/iw));d=max(0,min(1,(y1-iy)/ih))
        self.pdf_undo.append(self.pdf_doc.tobytes())
        pg=self.pdf_doc.load_page(self.pdf_page-1);w,h=pg.rect.width,pg.rect.height;rect=fitz.Rect(min(a,c)*w,(1-max(b,d))*h,max(a,c)*w,(1-min(b,d))*h)
        if self.pdf_tool=='freehand':
            pts=[(max(0,min(1,(x-ix)/iw))*w,(1-max(0,min(1,(y-iy)/ih)))*h) for x,y in points]
            an=pg.add_ink_annot([pts]);an.set_colors(stroke=self.pdf_color);an.set_border(width=2);an.update()
        elif self.pdf_tool=='highlight':an=pg.add_rect_annot(rect);an.set_colors(stroke=self.pdf_color,fill=self.pdf_color);an.set_opacity(.28);an.update()
        elif self.pdf_tool=='box':an=pg.add_rect_annot(rect);an.set_colors(stroke=self.pdf_color);an.set_border(width=1.5);an.update()
        elif self.pdf_tool=='line':an=pg.add_line_annot((a*w,(1-b)*h),(c*w,(1-d)*h));an.set_colors(stroke=self.pdf_color);an.update()
        elif self.pdf_tool=='erase':
            for an in list(pg.annots() or []):
                if an.rect.intersects(rect):pg.delete_annot(an)
        elif self.pdf_tool=='select':
            for an in list(pg.annots() or []):
                if an.rect.contains(fitz.Point(a*w,(1-b)*h)):self.pdf_selected=an;break
        self._render_pdf()
    def _pdf_save(self):
        try:
            if fitz is None:
                target=self._native_save_pdf();return self._saf_save_from_file(target,'application/pdf',os.path.basename(target))
            target=os.path.join(self.annot_dir,os.path.basename(self.pdf_path).rsplit('.',1)[0]+'_annotated.pdf')
            if os.path.exists(target):os.remove(target)
            self.pdf_doc.save(target,garbage=4,deflate=True);self.notice('نسخه نشانه‌گذاری‌شده ذخیره شد:\n'+target)
        except Exception as e:self.notice('ذخیره PDF ناموفق: '+str(e))
    def _pdf_close(self):
        try:
            if fitz is not None and self.pdf_doc:self.pdf_doc.close()
            if fitz is None and getattr(self,'pdf_native',None):self.pdf_native.close();self.pdf_native_pfd.close();self.pdf_native=None
        except:pass
        self.pdf_doc=None;self.pdf_popup.dismiss()
    def _illustration_file(self,category,material):
        names={'تیر':'beam_concrete.png','ستون':'column_concrete.png','سقف':'slab_concrete.png','فونداسیون':'foundation_concrete.png','دیوار برشی':'shear_wall_concrete.png','دیوار حائل':'retaining_wall.png','عمومی سازه':'general.png'}
        if category=='ستون' and material=='فولاد - BOX':name='column_steel_box.png'
        elif category=='ستون' and material=='فولاد - IPE':name='column_steel_ipe.png'
        elif str(material).startswith('فولاد'):name='general_steel.png'
        else:name=names.get(category,'general.png')
        return os.path.join(ROOT,'assets',name)
    def images_dialog(self):
        if not self.selected_id:return self.notice('ابتدا یک ضابطه را انتخاب کنید.')
        r=self.conn.execute('SELECT image_path,image_path2,title FROM rules WHERE id=?',(self.selected_id,)).fetchone()
        box=BoxLayout(orientation='vertical',spacing=dp(4),padding=dp(5));sc=ScrollView();imgs=GridLayout(cols=1,spacing=dp(4),size_hint_y=None);imgs.bind(minimum_height=imgs.setter('height'))
        for slot,path in [(1,r['image_path']),(2,r['image_path2'])]:
            if slot==1 and (not path or not os.path.isfile(path if os.path.isabs(path) else os.path.join(ROOT,path))):
                meta=self.conn.execute('SELECT category,material FROM rules WHERE id=?',(self.selected_id,)).fetchone();path=self._illustration_file(meta['category'],meta['material'])
            full=path if path and os.path.isabs(path) else os.path.join(ROOT,path or '')
            if full and os.path.isfile(full):imgs.add_widget(Image(source=full,size_hint_y=None,height=dp(210),allow_stretch=True,keep_ratio=True))
            imgs.add_widget(self._button(f'افزودن / تغییر تصویر {slot}',lambda s=slot:self._pick_image(s)))
            imgs.add_widget(self._button(f'ویرایش تصویر {slot}',lambda s=slot:self.image_editor(s)))
            imgs.add_widget(self._button(f'حذف تصویر اختصاصی {slot}',lambda s=slot:self._remove_image(s)))
        sc.add_widget(imgs);box.add_widget(sc);box.add_widget(self._button('بستن',lambda:p.dismiss()));p=self._popup('تصاویر ضابطه',box,.94)
    def _remove_image(self,slot):
        col='image_path' if slot==1 else 'image_path2';r=self.conn.execute(f'SELECT {col} FROM rules WHERE id=?',(self.selected_id,)).fetchone()
        path=r[0] if r else ''
        self.conn.execute(f'UPDATE rules SET {col}=?,updated=? WHERE id=?',('',datetime.now().isoformat(timespec='seconds'),self.selected_id));self.conn.commit()
        if path and os.path.isabs(path) and os.path.isfile(path):
            try:os.remove(path)
            except:pass
        self.notice(f'تصویر اختصاصی {slot} حذف شد؛ تصویر شماتیک پیش‌فرض در جایگاه اول حفظ می‌شود.')
    def _pick_image(self,slot):
        # Android SAF picker; desktop fallback uses Kivy FileChooser.
        if platform=='android':
            try:
                from jnius import autoclass
                from android import activity
                Intent=autoclass('android.content.Intent');intent=Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType('image/*')
                def got(req,res,data):
                    if res==-1 and data:
                        uri=data.getData();ctx=autoclass('org.kivy.android.PythonActivity').mActivity;stream=ctx.getContentResolver().openInputStream(uri);buf=bytearray();chunk=stream.read()
                        while chunk!=-1:buf.append(chunk);chunk=stream.read()
                        stream.close();self._store_image(bytes(buf),slot)
                activity.bind(on_activity_result=got);activity.startActivityForResult(intent,7001);return
            except Exception as e:return self.notice('انتخاب‌گر فایل اندروید اجرا نشد: '+str(e))
        from kivy.uix.filechooser import FileChooserListView
        fc=FileChooserListView(filters=['*.png','*.jpg','*.jpeg','*.webp']);box=BoxLayout(orientation='vertical');box.add_widget(fc);box.add_widget(self._button('انتخاب',lambda:self._store_image_file(fc.selection[0],slot) if fc.selection else None));self._popup('انتخاب تصویر',box,.9)
    def _store_image_file(self,path,slot):
        with open(path,'rb') as f:self._store_image(f.read(),slot)
    def _store_image(self,data,slot):
        try:
            im=PILImage.open(io.BytesIO(data)).convert('RGB');target=os.path.join(self.image_dir,f'rule_{self.selected_id}_{slot}.jpg');im.save(target,quality=94)
            col='image_path' if slot==1 else 'image_path2';self.conn.execute(f'UPDATE rules SET {col}=? WHERE id=?',(target,self.selected_id));self.conn.commit();self.notice('تصویر به ضابطه پیوست شد.')
        except Exception as e:self.notice('ثبت تصویر ناموفق: '+str(e))
    def image_editor(self,slot):
        r=self.conn.execute('SELECT category,material,image_path,image_path2 FROM rules WHERE id=?',(self.selected_id,)).fetchone();path=r['image_path' if slot==1 else 'image_path2']
        if not path or not os.path.isfile(path):path=self._illustration_file(r['category'],r['material']) if slot==1 else ''
        if not path or not os.path.isfile(path):return self.notice('ابتدا تصویر را انتخاب کنید.')
        if PILImage is None:return self.notice('کتابخانه Pillow در دسترس نیست.')
        self.edit_image=PILImage.open(path).convert('RGBA');self.edit_image_path=path;self.image_slot=slot;self.image_tool='pen';self.image_color=(220,20,20,255);self.image_undo=[];self.image_texts=[];self.image_selected_text=None;self.image_zoom=1.0
        box=BoxLayout(orientation='vertical',spacing=dp(3),padding=dp(4));tools=GridLayout(cols=4,size_hint_y=None,height=dp(184),spacing=dp(3))
        for name,tool in [('مداد','pen'),('هایلایت','highlight'),('مستطیل','rect'),('بیضی','ellipse'),('خط','line'),('فلش','arrow'),('پاک‌کن','eraser'),('متن','text'),('رنگ','color'),('بازگشت','undo'),('Undo','undo'),('بزرگ‌نمایی','zoom+'),('کوچک‌نمایی','zoom-')]:tools.add_widget(self._button(name,lambda t=tool:self._image_tool(t),font_size='11sp'))
        box.add_widget(tools);self.image_preview=Image(allow_stretch=True,keep_ratio=True);self.image_surface=DrawSurface(callback=self._image_stroke);self.image_layer=FloatLayout(size_hint=(None,None));self.image_layer.add_widget(self.image_preview);self.image_layer.add_widget(self.image_surface);sc=ScrollView();sc.add_widget(self.image_layer);box.add_widget(sc)
        row=GridLayout(cols=2,size_hint_y=None,height=dp(45));row.add_widget(self._button('ذخیره تصویر',self._save_image_edit));row.add_widget(self._button('بستن',lambda:p.dismiss()));box.add_widget(row);p=self._popup('ویرایشگر تصویر',box,.97);self.image_popup=p;self._render_image()
    def _image_tool(self,t):
        if t=='undo':
            if self.image_undo:
                snap=self.image_undo.pop();self.edit_image=snap[0];self.image_texts=snap[1];self._render_image()
        elif t=='color':self._color_dialog('image')
        elif t=='fit':self.image_zoom=1.0;self._render_image()
        elif t=='text':self.image_tool='text'
        elif t=='zoom+':self.image_zoom=min(3,self.image_zoom*1.2);self._render_image()
        elif t=='zoom-':self.image_zoom=max(.4,self.image_zoom*.83);self._render_image()
        else:self.image_tool=t
    def _render_image(self):
        im=self.edit_image.copy();d=ImageDraw.Draw(im)
        for item in self.image_texts:
            ft=ImageFont.truetype(FONT,item.get('size',28)) if os.path.isfile(FONT) else ImageFont.load_default();d.text((item['x'],item['y']),shape_fa(item['text']),font=ft,fill=item['color'],stroke_width=1,stroke_fill=(255,255,255,220))
        im.thumbnail((int(1100*self.image_zoom),int(1500*self.image_zoom)));self.image_surface.canvas.clear();self.image_surface.points=[];self.image_surface.preview=None;buf=io.BytesIO();im.save(buf,format='PNG');buf.seek(0);self.image_preview.texture=CoreImage(buf,ext='png').texture;self.image_preview.size=(im.width,im.height);self.image_preview.size_hint=(None,None);self.image_preview.pos=(0,0);self.image_surface.pos=(0,0);self.image_surface.size=(im.width,im.height);self.image_layer.size=(im.width,im.height)
    def _image_stroke(self,pts):
        if self.image_tool=='text':
            self.image_text_point=pts[0] if pts else None;return self._text_dialog('image')
        if self.image_tool=='select':
            if not pts:return
            w,h=self.edit_image.size;ix,iy=self.image_preview.pos;iw,ih=self.image_preview.size
            x=max(0,min(w,(pts[0][0]-ix)/max(iw,1)*w));y=max(0,min(h,(1-(pts[0][1]-iy)/max(ih,1))*h))
            if self.image_selected_text is not None and len(pts)>1:
                self.image_undo.append((self.edit_image.copy(),copy.deepcopy(self.image_texts)));item=self.image_texts[self.image_selected_text];item['x']=max(0,min(w,x));item['y']=max(0,min(h,y));self._render_image()
            else:
                self.image_selected_text=None
                for i,item in enumerate(self.image_texts):
                    if abs(x-item['x'])<max(100,len(item['text'])*25) and abs(y-item['y'])<80:self.image_selected_text=i;break
                self.notice('متن انتخاب شد؛ برای جابه‌جایی روی متن بکشید.' if self.image_selected_text is not None else 'متنی در این نقطه پیدا نشد.')
            return
        if len(pts)<2:return
        self.image_undo.append((self.edit_image.copy(),copy.deepcopy(self.image_texts)));draw=ImageDraw.Draw(self.edit_image,'RGBA');w,h=self.edit_image.size;ix,iy=self.image_preview.pos;iw,ih=self.image_preview.size
        coords=[(max(0,min(w,(x-ix)/max(iw,1)*w)),max(0,min(h,(1-(y-iy)/max(ih,1))*h))) for x,y in pts]
        color=self.image_color
        if self.image_tool=='pen':draw.line(coords,fill=color,width=max(3,w//500))
        elif self.image_tool=='highlight':
            overlay=PILImage.new('RGBA',self.edit_image.size,(0,0,0,0));ImageDraw.Draw(overlay).line(coords,fill=(255,220,0,90),width=max(14,w//35));self.edit_image.alpha_composite(overlay)
        elif self.image_tool=='eraser':draw.line(coords,fill=(255,255,255,255),width=max(20,w//25))
        elif self.image_tool=='rect':
            a,b=coords[0],coords[-1];draw.rectangle((min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])),outline=color,width=max(3,w//500))
        elif self.image_tool=='ellipse':
            a,b=coords[0],coords[-1];draw.ellipse((min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])),outline=color,width=max(3,w//500))
        elif self.image_tool in ('line','arrow'):
            draw.line(coords,fill=color,width=max(3,w//500))
            if self.image_tool=='arrow':
                x0,y0=coords[0];x1,y1=coords[-1];ang=math.atan2(y1-y0,x1-x0);L=max(20,w//30)
                draw.polygon([(x1,y1),(x1-L*math.cos(ang-.5),y1-L*math.sin(ang-.5)),(x1-L*math.cos(ang+.5),y1-L*math.sin(ang+.5))],fill=color)
        self._render_image()
    def _save_image_edit(self):
        try:
            out=self.edit_image.copy();d=ImageDraw.Draw(out)
            for item in self.image_texts:
                ft=ImageFont.truetype(FONT,item.get('size',28)) if os.path.isfile(FONT) else ImageFont.load_default();d.text((item['x'],item['y']),shape_fa(item['text']),font=ft,fill=item['color'],stroke_width=1,stroke_fill=(255,255,255,220))
            target=os.path.join(self.image_dir,f'rule_{self.selected_id}_{self.image_slot}_edited.png');out.save(target);col='image_path' if self.image_slot==1 else 'image_path2';self.conn.execute(f'UPDATE rules SET {col}=?,updated=? WHERE id=?',(target,datetime.now().isoformat(timespec='seconds'),self.selected_id));self.conn.commit();self.notice('تصویر ویرایش‌شده ذخیره و به ضابطه پیوست شد.');self.image_popup.dismiss()
        except Exception as e:self.notice('ذخیره تصویر ناموفق: '+str(e))
    def _color_dialog(self,target):
        box=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(5));colors={'قرمز':'#DC1414','آبی':'#1450DC','سبز':'#149646','زرد':'#FFD200','مشکی':'#000000','سفید':'#FFFFFF','بنفش':'#7A45B5'}
        for name,hexv in colors.items():box.add_widget(self._button(name,lambda h=hexv:self._set_color(target,h,p)))
        custom=FInput(text='#DC1414',hint_text='رنگ سفارشی به صورت #RRGGBB',multiline=False,size_hint_y=None,height=dp(42));box.add_widget(custom);box.add_widget(self._button('اعمال رنگ سفارشی',lambda:self._set_color(target,custom.text,p)))
        p=self._popup('انتخاب رنگ',box,.72)
    def _set_color(self,target,value,p):
        try:
            v=value.strip().lstrip('#')
            if len(v)!=6:raise ValueError()
            rgb=tuple(int(v[i:i+2],16) for i in (0,2,4))
            if target=='image':self.image_color=rgb+(255,)
            else:self.pdf_color=tuple(x/255 for x in rgb)
            p.dismiss()
        except Exception:self.notice('قالب رنگ نامعتبر است؛ نمونه صحیح #176B87 است.')
    def _text_dialog(self,target):
        box=BoxLayout(orientation='vertical',padding=dp(8));inp=FInput(hint_text='متن فارسی',multiline=True);box.add_widget(inp);box.add_widget(self._button('ثبت',lambda:self._apply_text(target,inp.text,p)));p=self._popup('افزودن متن',box,.4)
    def _apply_text(self,target,text,p):
        if not text:return
        if target=='pdf':
            if fitz is None:
                self.pdf_native_undo.append(copy.deepcopy(self.pdf_native_annotations));x,y=getattr(self,'pdf_text_point',(0.5,0.5));self.pdf_native_annotations.setdefault(self.pdf_page,[]).append({'tool':'text','x0':x,'y0':y,'x1':min(1,x+.15),'y1':min(1,y+.06),'text':text,'color':self.pdf_color});self._render_pdf()
            else:
                self.pdf_undo.append(self.pdf_doc.tobytes());pg=self.pdf_doc.load_page(self.pdf_page-1);pt=getattr(self,'pdf_text_point',None) or (self.pdf_image.x+40,self.pdf_image.top-55);ix,iy=self.pdf_image.pos;iw,ih=self.pdf_image.size;px=max(20,min(pg.rect.width-30,(pt[0]-ix)/max(iw,1)*pg.rect.width));py=max(20,min(pg.rect.height-20,(1-(pt[1]-iy)/max(ih,1))*pg.rect.height));pg.insert_text((px,py),shape_fa(text),fontfile=FONT if os.path.isfile(FONT) else None,fontsize=12,color=self.pdf_color);self._render_pdf()
        else:
            self.image_undo.append((self.edit_image.copy(),copy.deepcopy(self.image_texts)));pt=getattr(self,'image_text_point',None) or (self.image_preview.x+30,self.image_preview.top-50);ix,iy=self.image_preview.pos;iw,ih=self.image_preview.size;x=max(0,min(self.edit_image.width,(pt[0]-ix)/max(iw,1)*self.edit_image.width));y=max(0,min(self.edit_image.height,(1-(pt[1]-iy)/max(ih,1))*self.edit_image.height));self.image_texts.append({'x':x,'y':y,'text':text,'size':max(18,self.edit_image.width//45),'color':self.image_color});self.image_tool='select';self._render_image()
        p.dismiss()
    def _saf_pick(self,mime,callback):
        if platform!='android':return self.notice('انتخاب فایل در این نسخه فقط از طریق انتخاب‌گر اندروید انجام می‌شود.')
        try:
            from jnius import autoclass
            from android import activity
            Intent=autoclass('android.content.Intent');intent=Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType(mime)
            def result(req,res,data):
                if req!=7101:return
                try:activity.unbind(on_activity_result=result)
                except:pass
                if res==-1 and data:
                    uri=data.getData();ctx=autoclass('org.kivy.android.PythonActivity').mActivity;stream=ctx.getContentResolver().openInputStream(uri);buf=bytearray()
                    while True:
                        b=stream.read()
                        if b<0:break
                        buf.append(b)
                    stream.close();callback(bytes(buf))
            activity.bind(on_activity_result=result);activity.startActivityForResult(intent,7101)
        except Exception as e:self.notice('بازکردن انتخاب‌گر فایل ناموفق بود: '+str(e))
    def _saf_save(self,data,mime,filename,callback=None):
        if platform!='android':return self.notice('ذخیره در حافظه عمومی به انتخاب‌گر اندروید نیاز دارد.')
        try:
            from jnius import autoclass
            from android import activity
            Intent=autoclass('android.content.Intent');intent=Intent(Intent.ACTION_CREATE_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType(mime);intent.putExtra(Intent.EXTRA_TITLE,filename)
            def result(req,res,uri_intent):
                if req!=7102:return
                try:activity.unbind(on_activity_result=result)
                except:pass
                if res==-1 and uri_intent:
                    uri=uri_intent.getData();ctx=autoclass('org.kivy.android.PythonActivity').mActivity;stream=ctx.getContentResolver().openOutputStream(uri)
                    for start in range(0,len(data),65536):stream.write(data[start:start+65536])
                    stream.flush();stream.close()
                    if callback:callback()
                    else:self.notice('فایل با موفقیت ذخیره شد.')
            activity.bind(on_activity_result=result);activity.startActivityForResult(intent,7102)
        except Exception as e:self.notice('ذخیره فایل ناموفق بود: '+str(e))
    def import_export_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(6))
        box.add_widget(self._label('انتقال و ادغام اطلاعات بانک ضوابط'))
        box.add_widget(self._button('خروجی ضابطه انتخاب‌شده یا همه ضوابط',self.export_package))
        box.add_widget(self._button('ورود و ادغام بسته ضوابط',self.import_package))
        box.add_widget(self._button('بستن',lambda:p.dismiss()));p=self._popup('Import / Export',box,.42)
    def export_package(self):
        rows=[]
        if self.selected_id:
            rows=[dict(self.conn.execute('SELECT * FROM rules WHERE id=?',(self.selected_id,)).fetchone())]
        else:rows=[dict(r) for r in self.conn.execute('SELECT * FROM rules ORDER BY category,material,title').fetchall()]
        payload={'format':'SmartStructuralReport.Export','schema_version':1,'created':datetime.now().isoformat(),'records':rows}
        mem=io.BytesIO()
        with zipfile.ZipFile(mem,'w',zipfile.ZIP_DEFLATED) as z:
            for r in rows:
                for key in ('image_path','image_path2'):
                    path=r.get(key) or ''
                    if path and os.path.isfile(path):
                        arc=f"images/{r['id']}_{key}{os.path.splitext(path)[1]}";z.write(path,arc);r[key]=arc
                    elif path:r[key]=''
            z.writestr('records.json',json.dumps(payload,ensure_ascii=False,indent=2))
        self._saf_save(mem.getvalue(),'application/zip','bank_zaavabet_export.ssrpack')
    def import_package(self):
        def consume(data):
            try:
                with zipfile.ZipFile(io.BytesIO(data),'r') as z:
                    names=set(z.namelist());payload=json.loads(z.read('records.json').decode('utf-8'))
                    if payload.get('format')!='SmartStructuralReport.Export' or not isinstance(payload.get('records'),list):raise ValueError('ساختار بسته معتبر نیست.')
                    added=skipped=0;self.conn.execute('BEGIN')
                    for rec in payload['records']:
                        r=dict(rec)
                        if not all(k in r for k in ('category','material','title')):skipped+=1;continue
                        exists=self.conn.execute('SELECT id FROM rules WHERE category=? AND material=? AND title=?',(r['category'],r['material'],r['title'])).fetchone()
                        if exists:skipped+=1;continue
                        for key in ('image_path','image_path2'):
                            rel=r.get(key) or ''
                            if rel.startswith('images/') and rel in names:
                                ext=os.path.splitext(rel)[1] or '.png';target=os.path.join(self.image_dir,f'import_{datetime.now().strftime("%Y%m%d%H%M%S%f")}_{key}{ext}')
                                with open(target,'wb') as f:f.write(z.read(rel))
                                r[key]=target
                            elif rel.startswith('images/'):r[key]=''
                        cols=[x[1] for x in self.conn.execute('PRAGMA table_info(rules)').fetchall() if x[1]!='id' and x[1] in r]
                        self.conn.execute('INSERT INTO rules('+','.join(cols)+') VALUES('+','.join('?' for _ in cols)+')',[r.get(k,'') for k in cols]);added+=1
                    self.conn.commit();self.refresh_rules();self.notice(f'ورود اطلاعات انجام شد. اضافه‌شده: {added} | تکراری/ردشده: {skipped}')
            except Exception as e:
                try:self.conn.rollback()
                except:pass
                self.notice('ورود بسته ناموفق: '+str(e))
        self._saf_pick('application/zip',consume)
    def backup_info(self):
        box=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(5));box.add_widget(self._button('ایجاد پشتیبان کامل پایگاه داده',self.create_backup));box.add_widget(self._button('بازیابی آخرین پشتیبان',self.restore_latest_backup));box.add_widget(self._button('خروجی و ورود بسته ضوابط',self.import_export_dialog));box.add_widget(self._button('بستن',lambda:p.dismiss()));p=self._popup('پشتیبان‌گیری و بازیابی',box,.5)
    def create_backup(self):
        try:
            target=os.path.join(self.backup_dir,'structural_codes_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.db');dst=sqlite3.connect(target);self.conn.backup(dst);dst.close();self.notice('پشتیبان ایجاد شد:\n'+target)
        except Exception as e:self.notice('پشتیبان‌گیری ناموفق: '+str(e))
    def restore_latest_backup(self):
        files=sorted(glob.glob(os.path.join(self.backup_dir,'structural_codes_*.db')))
        if not files:return self.notice('نسخه پشتیبان موجود نیست.')
        src=files[-1];c=sqlite3.connect(src);ok=c.execute('PRAGMA integrity_check').fetchone()[0]=='ok';c.close()
        if not ok:return self.notice('فایل پشتیبان خراب است.')
        self.conn.close();shutil.copy2(src,self.db_path);self.conn=sqlite3.connect(self.db_path);self.conn.row_factory=sqlite3.Row;self.refresh_rules();self.notice('بازیابی با موفقیت انجام شد.')
    def settings_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(5));box.add_widget(self._label('مدیریت فهرست‌های عمومی و گزینه‌های اختصاصی هر گروه'))
        box.add_widget(self._button('مدیریت گروه‌های سازه',lambda:self._edit_options('category',self.options['category'])))
        cat=FSpinner(text=self.options['category'][0],values=self.options['category'],size_hint_y=None,height=dp(42),font_name=FONT);box.add_widget(self._label('گروه موردنظر برای تنظیم گزینه‌های اختصاصی'));box.add_widget(cat)
        box.add_widget(self._button('مدیریت مصالح گروه',lambda:self._edit_category_options('material',cat.raw_text)))
        box.add_widget(self._button('مدیریت شکل‌پذیری گروه',lambda:self._edit_category_options('ductility',cat.raw_text)))
        box.add_widget(self._button('مدیریت نوع سقف/فونداسیون گروه',lambda:self._edit_category_options('subtype',cat.raw_text)))
        box.add_widget(self._button('بستن',lambda:p.dismiss()));p=self._popup('تنظیمات و مدیریت فهرست‌ها',box,.8)
    def _edit_options(self,key,vals):
        box=BoxLayout(orientation='vertical',padding=dp(8));inp=FInput(text='، '.join(vals),multiline=True);box.add_widget(inp);box.add_widget(self._button('ذخیره',lambda:self._save_options(key,inp.text,p)));p=self._popup('ویرایش فهرست',box,.5)
    def _save_options(self,key,text,p):
        vals=[x.strip() for x in text.replace('\n','،').split('،') if x.strip()]
        if not vals:return self.notice('حداقل یک گزینه باید در فهرست باقی بماند.')
        self.options[key]=vals;self.preferences.setdefault('options',{})[key]=vals
        with open(os.path.join(self.data_dir,'user_preferences.json'),'w',encoding='utf-8') as f:json.dump(self.preferences,f,ensure_ascii=False,indent=2)
        if key=='category':self.cat.values=['همه گروه‌ها']+vals
        elif key=='material':self.mat.values=['همه مصالح']+vals
        elif key=='ductility':self.duct.values=['همه شکل‌پذیری']+vals
        elif key=='subtype':self.sub.values=['همه انواع']+vals
        p.dismiss();self.refresh_rules();self.notice('فهرست جدید ذخیره و در فیلترها اعمال شد.')
    def _edit_category_options(self,key,category):
        current=self.preferences.get('options',{}).get(key+'@'+category)
        if current is None:current={'material':self._materials_for,'ductility':self._ductility_for,'subtype':self._subtypes_for}[key](category)
        box=BoxLayout(orientation='vertical',padding=dp(8));inp=FInput(text='، '.join(current),multiline=True);box.add_widget(inp);box.add_widget(self._button('ذخیره',lambda:self._save_category_options(key,category,inp.text,p)));p=self._popup('ویرایش گزینه‌های '+category,box,.5)
    def _save_category_options(self,key,category,text,p):
        vals=[x.strip() for x in text.replace('\n','،').split('،') if x.strip()]
        if not vals and key=='material':return self.notice('حداقل یک نوع مصالح لازم است.')
        self.preferences.setdefault('options',{})[key+'@'+category]=vals
        with open(os.path.join(self.data_dir,'user_preferences.json'),'w',encoding='utf-8') as f:json.dump(self.preferences,f,ensure_ascii=False,indent=2)
        p.dismiss();self.notice('گزینه‌های اختصاصی گروه ذخیره شد.')
    def page_mapping_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(6));sc=ScrollView();g=GridLayout(cols=1,spacing=dp(3),size_hint_y=None);g.bind(minimum_height=g.setter('height'))
        for name,val in self.page_mappings.items():
            row=BoxLayout(size_hint_y=None,height=dp(42));row.source_key=name;row.add_widget(self._label(name));inp=FInput(text=str(val),multiline=False,size_hint_x=.22);row.add_widget(inp);g.add_widget(row)
        sc.add_widget(g);box.add_widget(sc);box.add_widget(self._button('ذخیره نگاشت‌ها',lambda:self._save_page_mappings(g,p)));p=self._popup('تطبیق صفحه چاپی و PDF',box,.9)
    def _save_page_mappings(self,g,p):
        data={}
        for row in g.children:
            if isinstance(row,BoxLayout):
                inp=next((x for x in row.children if isinstance(x,FInput)),None);lab=next((x for x in row.children if isinstance(x,FLabel)),None)
                if inp and lab:
                    try:data[row.source_key]=int(inp.text)
                    except:pass
        self.page_mappings=data
        with open(os.path.join(self.data_dir,'page_mappings.json'),'w',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
        p.dismiss();self.notice('نگاشت صفحات ذخیره شد.')
    def print_dialog(self):
        box=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(6))
        total=self.conn.execute('SELECT COUNT(*) FROM rules').fetchone()[0]
        box.add_widget(self._label(f'تعداد کل ضوابط: {total}'))
        box.add_widget(self._button('تهیه PDF همه ضوابط',lambda:(p.dismiss(),self.export_rules_pdf(False))))
        if self.selected_id:box.add_widget(self._button('تهیه PDF ضابطه انتخاب‌شده',lambda:(p.dismiss(),self.export_rules_pdf(True))))
        box.add_widget(self._button('انصراف',lambda:p.dismiss()));p=self._popup('تهیه گزارش و چاپ PDF',box,.42)
    def export_rules_pdf(self,selected_only=False):
        if fitz is None and platform=='android':
            try:
                target=self._native_report_pdf(selected_only);return self._saf_save_from_file(target,'application/pdf',os.path.basename(target))
            except Exception as e:return self.notice('ساخت گزارش PDF ناموفق: '+str(e))
        if fitz is None or PILImage is None:return self.notice('موتور PDF و تصویر برای ساخت گزارش در دسترس نیست.')
        try:
            out=os.path.join(self.data_dir,'گزارش_کامل_ضوابط_سازه.pdf');output=fitz.open()
            rows=self.conn.execute('SELECT * FROM rules WHERE id=?',(self.selected_id,)).fetchall() if selected_only and self.selected_id else self.conn.execute('SELECT * FROM rules ORDER BY category,material,title').fetchall()
            font_path=FONT if os.path.isfile(FONT) else None
            def ft(size):
                try:return ImageFont.truetype(font_path,size) if font_path else ImageFont.load_default()
                except:return ImageFont.load_default()
            def rtl(draw,xy,txt,font,fill):
                val=shape_fa(str(txt or '—'))
                try:draw.text(xy,val,font=font,fill=fill,anchor='ra')
                except:draw.text(xy,val,font=font,fill=fill)
            def wrap(draw,txt,font,maxw):
                words=str(txt or '—').replace('\n',' ').split();lines=[];line=''
                for word in words:
                    candidate=(line+' '+word).strip()
                    try:width=draw.textbbox((0,0),shape_fa(candidate),font=font,direction='rtl')[2]
                    except:width=draw.textbbox((0,0),shape_fa(candidate),font=font)[2]
                    if width>maxw and line:lines.append(line);line=word
                    else:line=candidate
                if line:lines.append(line)
                return lines or ['—']
            code_cache={}
            for idx,r in enumerate(rows,1):
                W,H=1240,1754;im=PILImage.new('RGB',(W,H),'white');d=ImageDraw.Draw(im)
                d.rectangle((35,35,W-35,H-35),outline='#27445b',width=3);d.rectangle((35,35,W-35,145),fill='#17324d')
                rtl(d,(W-70,85),TITLE,ft(36),'white');d.text((70,180),f'{idx} / {len(rows)}',font=ft(18),fill='#526575')
                fields=[('عنوان ضابطه',r['title']),('نوع مقطع / مصالح / نوع',f"{r['category']} / {r['material']} / {r['subtype'] or '—'}"),('شکل‌پذیری',r['ductility']),('شرح ضابطه',r['description']),('مقدار / رابطه',r['value_text']),('شرایط و استثناها',r['conditions']),('منبع',r['source']),('بند آیین‌نامه',r['clause']),('صفحه چاپی کتاب',r['page']),('ویرایش',r['edition']),('وضعیت',r['status'])]
                text_top,text_bottom=220,970;maxw=W-170;chosen=None
                for size in range(22,9,-1):
                    f=ft(size);lh=size+9;blocks=[];total=0
                    for label,value in fields:
                        lines=wrap(d,f'{label}: {value or "—"}',f,maxw);blocks.append((lines,lh,f));total+=len(lines)*lh+4
                    if total<=text_bottom-text_top:chosen=blocks;break
                if chosen is None:
                    f=ft(10);chosen=[(wrap(d,f'{label}: {value or "—"}',f,maxw),15,f) for label,value in fields]
                y=text_top
                for lines,lh,f in chosen:
                    for line in lines:
                        if y+lh>text_bottom:break
                        rtl(d,(W-85,y),line,f,'#172b3b');y+=lh
                    y+=3
                zone=1010;d.line((65,zone-22,W-65,zone-22),fill='#b9c7d2',width=2);rtl(d,(W-85,zone+5),'تصویر ضابطه و صفحه مرجع آیین‌نامه',ft(20),'#27445b')
                rule_imgs=[]
                for key in ('image_path','image_path2'):
                    rel=r[key] or '';src=rel if os.path.isabs(rel) else os.path.join(ROOT,rel)
                    if rel and os.path.isfile(src):rule_imgs.append(src)
                if not rule_imgs:
                    names={'تیر':'beam_concrete.png','ستون':'column_concrete.png','سقف':'slab_concrete.png','فونداسیون':'foundation_concrete.png','دیوار برشی':'shear_wall_concrete.png','دیوار حائل':'retaining_wall.png','عمومی سازه':'general.png'}
                    if r['category']=='ستون' and r['material']=='فولاد - BOX':name='column_steel_box.png'
                    elif r['category']=='ستون' and r['material']=='فولاد - IPE':name='column_steel_ipe.png'
                    elif str(r['material']).startswith('فولاد'):name='general_steel.png'
                    else:name=names.get(r['category'],'general.png')
                    src=os.path.join(ROOT,'assets',name)
                    if os.path.isfile(src):rule_imgs=[src]
                x=70;ry=zone+48;maxh=500
                for src in rule_imgs[:2]:
                    try:
                        pic=PILImage.open(src).convert('RGB');pic.thumbnail((280,maxh));im.paste(pic,(x,ry));d.rectangle((x-2,ry-2,x+pic.width+2,ry+pic.height+2),outline='#8799a8',width=2);x+=300
                    except:pass
                doc=self._doc_for_source(r['source']);page_text=str(r['page'] or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')).strip()
                if doc and page_text:
                    try:
                        pnum=int(''.join(ch for ch in page_text if ch.isdigit()))+int(self.page_mappings.get(doc['label'],0));path=os.path.join(ROOT,'assets','codes',doc['file'])
                        if path not in code_cache:code_cache[path]=fitz.open(path)
                        srcdoc=code_cache[path]
                        if 1<=pnum<=len(srcdoc):
                            pix=srcdoc[pnum-1].get_pixmap(matrix=fitz.Matrix(.65,.65),alpha=False);ref=PILImage.frombytes('RGB',(pix.width,pix.height),pix.samples);ref.thumbnail((470,maxh));rx=W-85-ref.width;im.paste(ref,(rx,ry));d.rectangle((rx-2,ry-2,rx+ref.width+2,ry+ref.height+2),outline='#8799a8',width=2);rtl(d,(W-85,ry+ref.height+25),f'صفحه کتاب {page_text} | صفحه PDF {pnum}',ft(16),'#526575')
                        else:rtl(d,(W-85,ry+60),'شماره صفحه مرجع خارج از محدوده PDF است.',ft(16),'#a33a3a')
                    except Exception as e:rtl(d,(W-85,ry+60),'درج تصویر مرجع ناموفق بود: '+str(e)[:50],ft(15),'#a33a3a')
                else:rtl(d,(W-85,ry+60),'برای این ضابطه منبع یا شماره صفحه ثبت نشده است.',ft(16),'#526575')
                d.line((65,H-100,W-65,H-100),fill='#cbd5df',width=2);rtl(d,(W-75,H-78),f'تاریخ تهیه: {datetime.now().strftime("%Y-%m-%d")} | هر ضابطه در یک صفحه مستقل A4',ft(16),'#526575')
                stream=io.BytesIO();im.save(stream,format='JPEG',quality=88,optimize=True);page=output.new_page(width=595.28,height=841.89);page.insert_image(page.rect,stream=stream.getvalue());im.close()
            for srcdoc in code_cache.values():srcdoc.close()
            if not output.page_count:raise ValueError('موردی برای چاپ وجود ندارد.')
            output.save(out,garbage=4,deflate=True);count=output.page_count;output.close()
            with open(out,'rb') as f:data=f.read()
            self._saf_save(data,'application/pdf','گزارش_کامل_ضوابط_سازه.pdf',lambda:self.notice(f'گزارش PDF با {count} صفحه A4 ساخته و ذخیره شد.'))
        except Exception as e:
            try:output.close()
            except:pass
            self.notice('ساخت گزارش PDF ناموفق: '+str(e))
    def on_stop(self):
        try:
            if self.pdf_doc:self.pdf_doc.close()
            self.conn.commit();self.conn.close()
        except:pass

if __name__=='__main__': StructuralAndroidApp().run()
