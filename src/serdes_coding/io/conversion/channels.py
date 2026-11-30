"""Channel rows are user inputs, not Ad Hoc mapping targets."""
from pathlib import Path
from .draft import MappingStatus, ProjectFieldDraft
from .mapping_rules import is_enabled

COLUMNS = {'S4P Path':3, 'Port Order':4, 'Use':5}


def channel_errors(fields, version='93A'):
    rows = {}
    for f in fields:
        if f.sheet=='channels':
            name,column=f.parameter.rsplit('.',1)
            rows.setdefault(name,{})[column]=f.value
    errors=[]
    victims=0
    for name,row in rows.items():
        if not is_enabled(row.get('Use',True)):continue
        victims += name.lower().startswith('victim[')
        path=Path(str(row.get('S4P Path') or ''))
        allowed={'.s2p', '.s4p'} if version=='178A' else {'.s4p'}
        if not path.is_file() or path.suffix.lower() not in allowed:
            formats='S2P or S4P' if version=='178A' else 'S4P'
            errors.append(f'{name}: select an existing {formats} file')
    if victims!=1:errors.append('Exactly one enabled victim channel is required')
    return errors


def replace_channels(draft, channels):
    """channels is a list of (kind, values); preserve settings provided by UI."""
    draft.fields[:]=[f for f in draft.fields if f.sheet!='channels']
    counts={'victim':-1, 'next':0, 'fext':0}
    for row,(kind,values) in enumerate(channels,start=4):
        kind=kind.lower()
        if kind not in {'victim','next','fext'}:raise ValueError('Invalid channel kind')
        counts[kind]+=1
        name=f'{kind}[{counts[kind]}]'
        for key,column in COLUMNS.items():
            value=values[key]
            draft.fields.append(ProjectFieldDraft('channels',row,column,'block_source',f'{name}.{key}','channel',value,None,'User-selected channel',value,MappingStatus.OVERRIDE))
    draft.changed.add(('channels','__rows__'))


def write_fields(workbook, fields):
    """Clear removed channel rows; explicitly assign None (cell(...,None) is a no-op)."""
    sheet=workbook['channels']
    headers={sheet.cell(3,column).value:column for column in range(1,sheet.max_column+1)}
    domain_column=headers.get('Domain')
    for row in sheet.iter_rows(min_row=4):
        for cell in row:cell.value=None
    for f in fields:
        sheet=workbook[f.sheet]
        sheet.cell(f.row,f.value_column).value=f.value
        if f.sheet=='fixed_config':
            fixed_headers={str(sheet.cell(3, col).value).strip(): col
                           for col in range(1, sheet.max_column+1) if sheet.cell(3, col).value is not None}
            parameter_col=fixed_headers['Parameter']
            if sheet.cell(f.row,parameter_col).value is None:
                for name,value in [('Parameter',f.parameter),('Domain',f.domain),
                                   ('Parameter Class',f.parameter_class),('Unit',f.unit),
                                   ('Description',f.description)]:
                    if name in fixed_headers:sheet.cell(f.row,fixed_headers[name]).value=value
        if f.sheet=='channels':
            kind,index=f.parameter.split(']',1)[0].split('[')
            sheet.cell(f.row,1).value=kind
            sheet.cell(f.row,2).value=int(index)
            if domain_column is not None:
                sheet.cell(f.row,domain_column).value='block_source'
