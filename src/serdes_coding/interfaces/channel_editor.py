"""Editable victim/NEXT/FEXT references, independent of source mapping."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog
from ..io.conversion.channels import COLUMNS, replace_channels
from ..io.conversion.mapping_rules import is_enabled


class ChannelEditor(ttk.LabelFrame):
    def __init__(self,parent,project_root,on_change):
        super().__init__(parent,text='Reference channels',padding=4)
        self.project_root=project_root
        self.on_change=on_change
        self.version='178A'
        self.kind=tk.StringVar(value='victim')
        defaults={'S4P Path':'','Port Order':'0,1,2,3','Use':'True'}
        self.values={k:tk.StringVar(value=v) for k,v in defaults.items()}
        listing=ttk.Frame(self)
        listing.pack(fill='x')
        listing.columnconfigure(0,weight=1)
        self.tree=ttk.Treeview(listing,columns=('kind',*COLUMNS),show='headings',height=8)
        for name in ('kind',*COLUMNS):
            self.tree.heading(name,text=name)
            self.tree.column(name,width=700 if name=='S4P Path' else 100,stretch=name=='S4P Path')
        self.tree.grid(row=0,column=0,sticky='ew')
        scrollbar=ttk.Scrollbar(listing,orient='vertical',command=self.tree.yview)
        scrollbar.grid(row=0,column=1,sticky='ns')
        horizontal=ttk.Scrollbar(listing,orient='horizontal',command=self.tree.xview)
        horizontal.grid(row=1,column=0,sticky='ew')
        self.tree.configure(yscrollcommand=scrollbar.set,xscrollcommand=horizontal.set)
        self.tree.bind('<<TreeviewSelect>>',self.select)

        form=ttk.Frame(self)
        form.pack(fill='x',pady=(6,0))
        form.columnconfigure(1,weight=1)
        ttk.Label(form,text='Channel kind').grid(row=0,column=0,sticky='w',padx=(0,6))
        ttk.Combobox(form,textvariable=self.kind,values=('victim','fext','next'),width=10,state='readonly').grid(row=1,column=0,sticky='ew',padx=(0,6))
        self.path_label=ttk.Label(form,text='Touchstone path (S2P/S4P)')
        self.path_label.grid(row=0,column=1,sticky='w')
        ttk.Entry(form,textvariable=self.values['S4P Path']).grid(row=1,column=1,sticky='ew')
        self.browse_button=ttk.Button(form,text='Browse…',command=self.browse)
        self.browse_button.grid(row=1,column=2,padx=6)
        ttk.Label(form,text='Port order (0-based)').grid(row=0,column=3,sticky='w')
        ttk.Entry(form,textvariable=self.values['Port Order'],width=14).grid(row=1,column=3,sticky='ew',padx=(0,6))
        ttk.Label(form,text='Use channel').grid(row=0,column=4,sticky='w')
        ttk.Combobox(form,textvariable=self.values['Use'],values=('True','False'),width=8,state='readonly').grid(row=1,column=4,sticky='ew')

        actions=ttk.Frame(self)
        actions.pack(fill='x',pady=(6,0))
        ttk.Label(actions,text='Select a row above to update or remove it.').pack(side='left')
        for label,command in [('Add channel',self.add),('Update selected',self.update_row),('Remove selected',self.remove)]:
            ttk.Button(actions,text=label,command=command).pack(side='left',padx=(8,0))

    def select(self,*_):
        items=self.tree.selection()
        if items:
            values=self.tree.item(items[0],'values');self.kind.set(values[0])
            for key,value in zip(COLUMNS,values[1:]):self.values[key].set(value)

    def set_version(self, version):
        self.version=version
        label='Touchstone path (S2P/S4P)' if version=='178A' else 'S4P path'
        self.path_label.configure(text=label)
        self.tree.heading('S4P Path',text=label)

    def browse(self):
        filetypes=[('Touchstone S2P/S4P','*.s2p *.s4p')] if self.version=='178A' else [('Touchstone S4P','*.s4p')]
        path=filedialog.askopenfilename(initialdir=self.project_root/'reference_data/COM_channel_data',filetypes=filetypes)
        if path:self.values['S4P Path'].set(path)

    def row(self):return (self.kind.get(),*(v.get() for v in self.values.values()))

    def add(self):self.tree.insert('','end',values=self.row());self.on_change()

    def update_row(self):
        for iid in self.tree.selection():self.tree.item(iid,values=self.row())
        self.on_change()

    def remove(self):self.tree.delete(*self.tree.selection());self.on_change()

    def load(self,draft):
        self.tree.delete(*self.tree.get_children())
        rows={}
        for field in draft.fields:
            if field.sheet=='channels':
                identity,column=field.parameter.rsplit('.',1)
                kind=identity.split('[',1)[0].lower()
                rows.setdefault(field.row,{'kind':kind})[column]=field.value
        for row in rows.values():
            if row.get('S4P Path') and hasattr(draft,'source_path'):
                from ..io.com_excel_common import _resolve_channel_path
                row['S4P Path']=_resolve_channel_path(draft.source_path,str(row['S4P Path']))
            self.tree.insert('','end',values=(row['kind'],*(row.get(k,'') for k in COLUMNS)))

    def apply(self,draft):
        channels=[]
        for iid in self.tree.get_children():
            row=self.tree.item(iid,'values');values=dict(zip(COLUMNS,row[1:]))
            if values['S4P Path']:
                path=Path(values['S4P Path']).expanduser().resolve()
                if not path.is_relative_to((self.project_root/'reference_data/COM_channel_data').resolve()):
                    raise ValueError('Channel files must remain under reference_data/COM_channel_data')
                values['S4P Path']=str(path)
            values['Use']=is_enabled(values['Use'])
            channels.append((row[0],values))
        replace_channels(draft,channels)
