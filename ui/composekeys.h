#pragma once
#include <QtWidgets>

// Touch keyboard for the four compose fields. Keep focus and selection in the
// editor while tapping keys, including when switching to the symbols page.
class ComposeKeys final : public QWidget {
    QPlainTextEdit *editor;
    QPushButton *shift,*caps,*symbols;
    QVector<QPushButton*> shifted;
    QStackedWidget *pages;

    static QHBoxLayout *row(QVBoxLayout *rows) {
        auto r=new QHBoxLayout;
        r->setSpacing(7);
        rows->addLayout(r);
        return r;
    }
    static QPushButton *key(QHBoxLayout *r,QString text,int weight=2) {
        auto b=new QPushButton(text);
        b->setFocusPolicy(Qt::NoFocus);
        b->setAutoDefault(false);
        b->setSizePolicy(QSizePolicy::Ignored,QSizePolicy::Expanding);
        r->addWidget(b,weight);
        return b;
    }
    void updateCase() {
        const bool upper=caps->isChecked()!=shift->isChecked();
        for(auto b:shifted){
            const auto c=b->property("plain").toString();
            const bool useShift=c.at(0).isLetter()?upper:shift->isChecked();
            const auto text=useShift?b->property("upper").toString():c;
            b->setText(text=="&"?"&&":text);
        }
    }
    void insert(QString text) {
        editor->insertPlainText(text);
        shift->setChecked(false);
    }
    void characters(QHBoxLayout *r,QString chars,QString shiftedChars={}) {
        for(int i=0;i<chars.size();++i){
            QChar c=chars[i];
            auto b=key(r,c=='&'?"&&":QString(c));
            if(c.isLetter() || !shiftedChars.isEmpty()){
                shifted.append(b);
                b->setProperty("plain",QString(c));
                b->setProperty("upper",QString(c.isLetter()?c.toUpper():shiftedChars.at(i)));
            }
            connect(b,&QPushButton::clicked,this,[=]{
                insert(b->text()=="&&"?"&":b->text());
            });
        }
    }
    void eraseKey(QHBoxLayout *r) {
        auto erase=key(r,"Backspace",3);
        erase->setProperty("functionKey",true);
        erase->setAutoRepeat(true);
        erase->setAutoRepeatDelay(450);
        erase->setAutoRepeatInterval(80);
        connect(erase,&QPushButton::clicked,this,[this]{editor->textCursor().deletePreviousChar();});
    }
    QVBoxLayout *addPage() {
        auto page=new QWidget;
        pages->addWidget(page);
        auto rows=new QVBoxLayout(page);
        rows->setContentsMargins(0,0,0,0);
        rows->setSpacing(7);
        return rows;
    }
public:
    ComposeKeys(QPlainTextEdit *input,bool multiline):editor(input) {
        setObjectName("composeKeys");
        setFixedHeight(5*59+4*7);
        setStyleSheet(
            "#composeKeys QPushButton{font-size:20px;font-weight:bold;color:#edf3f9;background:#24313e;"
            "border:1px solid #435466;border-radius:6px;padding:0;min-height:48px;}"
            "#composeKeys QPushButton[functionKey=true]{font-size:17px;background:#1a2938;color:#a7e7ff;}"
            "#composeKeys QPushButton:checked{background:#22536c;border-color:#79dccc;color:white;}"
            "#composeKeys QPushButton:pressed{background:#375778;}");
        auto rows=new QVBoxLayout(this);
        rows->setContentsMargins(0,0,0,0);
        rows->setSpacing(7);
        pages=new QStackedWidget;
        rows->addWidget(pages,1);
        auto abc=addPage();
        characters(row(abc),"1234567890","!@#$%^&*()");
        characters(row(abc),"qwertyuiop");
        auto home=row(abc);
        home->addStretch(1);
        characters(home,"asdfghjkl");
        home->addStretch(1);
        auto bottom=row(abc);
        shift=key(bottom,"Shift",3);
        characters(bottom,"zxcvbnm");
        eraseKey(bottom);

        auto punctuation=addPage();
        characters(row(punctuation),"1234567890");
        characters(row(punctuation),"!@#$%^&*()");
        characters(row(punctuation),"-_=+[]{}\\|");
        auto last=row(punctuation);
        characters(last,";:'\"<>/?`~");
        eraseKey(last);

        auto controls=row(rows);
        symbols=key(controls,"Symbols",3);
        caps=key(controls,"Caps");
        characters(controls,"@,");
        auto space=key(controls,"Space",8);
        characters(controls,".-");
        if(multiline){
            auto enter=key(controls,"Enter",3);
            enter->setProperty("functionKey",true);
            connect(enter,&QPushButton::clicked,this,[this]{insert("\n");});
        }else characters(controls,"_");
        for(auto b:{shift,caps,symbols}){
            b->setProperty("functionKey",true);
            b->setCheckable(true);
        }
        connect(shift,&QPushButton::toggled,this,[this]{updateCase();});
        connect(caps,&QPushButton::toggled,this,[this]{updateCase();});
        connect(symbols,&QPushButton::toggled,this,[this](bool on){
            shift->setChecked(false);
            symbols->setText(on?"Letters":"Symbols");
            caps->setEnabled(!on);
            pages->setCurrentIndex(on?1:0);
        });
        connect(space,&QPushButton::clicked,this,[this]{insert(" ");});
    }
};
