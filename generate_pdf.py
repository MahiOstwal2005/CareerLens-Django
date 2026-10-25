
from fpdf import FPDF

class PDF(FPDF):
    def header(self):
        self.set_font('helvetica', 'B', 15)
        self.cell(0, 10, 'CareerLens Project Documentation', new_x='LMARGIN', new_y='NEXT', align='C')
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font('helvetica', 'I', 8)
        self.cell(0, 10, f'Page {self.page_no()}', align='C')

def clean_text(text):
    text = text.replace('**', '').replace('*', '').replace('_', '').replace('', '')
    text = text.replace('\u2019', chr(39)).replace('\u2013', '-').replace('\u2014', '-')
    text = text.encode('latin-1', 'replace').decode('latin-1')
    return text

def create_pdf(text_file, output_pdf):
    pdf = PDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    
    with open(text_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()
        
    for line in lines:
        line = line.strip('\n')
        if not line:
            pdf.ln(5)
            continue
            
        line = clean_text(line)
        
        if line.startswith('# '):
            pdf.set_font('helvetica', 'B', 16)
            pdf.cell(0, 10, line.replace('# ', ''), new_x='LMARGIN', new_y='NEXT')
            pdf.ln(2)
        elif line.startswith('## '):
            pdf.set_font('helvetica', 'B', 14)
            pdf.cell(0, 10, line.replace('## ', ''), new_x='LMARGIN', new_y='NEXT')
            pdf.ln(2)
        elif line.startswith('### '):
            pdf.set_font('helvetica', 'B', 12)
            pdf.cell(0, 10, line.replace('### ', ''), new_x='LMARGIN', new_y='NEXT')
            pdf.ln(1)
        elif line.startswith('- '):
            pdf.set_font('helvetica', '', 11)
            pdf.multi_cell(0, 7, '    ' + line)
        else:
            pdf.set_font('helvetica', '', 11)
            pdf.multi_cell(0, 7, line)
            
    pdf.output(output_pdf)

create_pdf(r'C:\Users\lenovo\.gemini\antigravity\brain\b64f41eb-f48e-4d06-b043-2952a34fd97d\exam_project_documentation.md', r'C:\Users\lenovo\Downloads\CareerLens\CareerLens\CareerLens_Project_Report.pdf')
print('PDF created successfully!')

