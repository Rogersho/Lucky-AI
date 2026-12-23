NAVY, BLUE, GREY, ORANGE, RED = "#0B1747", "#0F4CFF", "#6F7694", "#F79A1E", "#D92D3A"

STYLE = f"""
* {{ font-family: 'Roboto', 'Segoe UI'; font-size: 14px; color: {NAVY}; }}
QDialog, QMenu, QInputDialog {{ background: #FFFFFF; }}
QMenu {{ border: 1px solid #DDE0EE; padding: 4px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: #ECEDF8; }}
QLineEdit, QComboBox {{ background: #ECEDF8; border: 2px solid #ECEDF8; border-radius: 10px; padding: 8px 10px;
                        selection-background-color: {BLUE}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus {{ border-color: #A9BCFF; }}
QComboBox QAbstractItemView {{ background: white; selection-background-color: #DCE4FF; selection-color: {NAVY}; }}
#chat, #chatBody {{ background: transparent; border: none; }}
#mine {{ background: {BLUE}; color: white; border-radius: 16px; border-bottom-right-radius: 5px;
         selection-background-color: {NAVY}; }}
#theirs {{ background: #ECEDF8; border-radius: 16px; border-bottom-left-radius: 5px; }}
#problem {{ background: #FDECEE; border-radius: 16px; border-bottom-left-radius: 5px; }}
#steps {{ color: #5F6685; font-size: 13px; }}
#plan {{ background: #ECEDF8; border-radius: 16px; border-bottom-left-radius: 5px; }}
#composer {{ background: #ECEDF8; border: 2px solid #ECEDF8; border-radius: 20px; padding: 7px 12px; font-size: 15px;
             selection-background-color: {BLUE}; selection-color: white; }}
#composer:focus {{ border-color: #A9BCFF; }}
#composer:disabled {{ color: #A3A8BF; }}
#name {{ font-size: 16px; font-weight: 600; }}
#tool {{ background: transparent; border-radius: 9px; padding: 4px; }}
#tool:hover {{ background: #F1F2FB; }}
#link {{ background: transparent; color: {BLUE}; padding: 3px 0; font-size: 13px; }}
#link:hover {{ color: {NAVY}; }}
#allOn {{ background: #FFF0D9; border-radius: 11px; padding: 4px 10px; font-size: 12px; font-weight: 600; }}
#allOn:hover {{ background: #FFE3B8; }}
#send {{ background: transparent; border-radius: 20px; padding: 0; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #CDD1E4; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
#line {{ background: #E6E8F2; border: none; }}
#row {{ background: transparent; border: none; border-radius: 10px; padding: 6px 8px; text-align: left;
        font-size: 17px; font-weight: 500; }}
#row:hover, #row:focus {{ background: #F1F2FB; }}
#row:disabled {{ color: #A3A8BF; }}
QPushButton {{ background: #ECEDF8; border: none; border-radius: 10px; padding: 9px 16px; font-weight: 500; }}
QPushButton:hover {{ background: #DFE2F4; }}
QPushButton:focus {{ outline: none; border: 2px solid #A9BCFF; }}
QPushButton:disabled {{ color: #A3A8BF; }}
#primary {{ background: {BLUE}; color: white; font-weight: 600; }}
#primary:hover {{ background: #2F64FF; }}
#primary:disabled {{ background: #B9C6F5; }}
#status {{ color: #5F6685; font-size: 13px; padding-left: 6px; }}
#hint {{ color: #5F6685; font-size: 13px; }}
#approval {{ background: #FFF6E9; border: 1px solid {ORANGE}; border-radius: 16px; border-bottom-left-radius: 5px; }}
#approvalTitle {{ font-weight: 600; font-size: 15px; }}
#quote {{ background: white; border-radius: 8px; }}
QListWidget {{ background: transparent; border: none; }}
QListWidget::item {{ padding: 8px; border-radius: 8px; }}
QListWidget::item:hover, QListWidget::item:selected {{ background: #F1F2FB; color: {NAVY}; }}
QToolTip {{ background: white; color: {NAVY}; border: 1px solid #DDE0EE; }}
"""
