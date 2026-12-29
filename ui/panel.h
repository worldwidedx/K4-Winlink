#pragma once
#include <QtWidgets>
#include "store.h"
#include "passwordkeys.h"
#include "composekeys.h"
#include "gatewaylist.h"
#include <functional>

// Keep long mail headers on one line. The message view uses the original text.
class InboxLine final : public QLabel {
    QString original;
public:
    InboxLine(QString text,QString role):original(text.simplified()) {
        setTextFormat(Qt::PlainText);
        setProperty("role",role);
        setSizePolicy(QSizePolicy::Ignored,QSizePolicy::Preferred);
        setText(original);
    }
protected:
    void resizeEvent(QResizeEvent *e) override {
        QLabel::resizeEvent(e);
        setText(fontMetrics().elidedText(original,Qt::ElideRight,contentsRect().width()));
    }
};

// KUI's native checkbox outline disappears against the Winlink background.
// Keep Qt's label, focus, keyboard and tap handling, and draw both states here.
class PanelCheckBox final : public QCheckBox {
public:
    using QCheckBox::QCheckBox;
protected:
    void paintEvent(QPaintEvent *event) override {
        QCheckBox::paintEvent(event);
        QStyleOptionButton opt;
        initStyleOption(&opt);
        const auto box=style()->subElementRect(QStyle::SE_CheckBoxIndicator,&opt,this);
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        p.translate(box.topLeft());
        p.scale(box.width()/34.,box.height()/34.);
        const QColor blue("#68d6ff"), ink("#051621");
        p.setPen(QPen(isChecked()?blue:QColor("#d5efff"),3));
        p.setBrush(isChecked()?blue:QColor("#18222d"));
        p.drawRoundedRect(QRectF(1.5,1.5,31,31),5,5);
        if(isChecked()){
            p.setPen(QPen(ink,4.5,Qt::SolidLine,Qt::RoundCap,Qt::RoundJoin));
            QPainterPath tick;
            tick.moveTo(8,17);tick.lineTo(14.5,23.5);tick.lineTo(26,10);
            p.drawPath(tick);
        }
    }
};

class Panel : public QWidget {
public:
    using Action=std::function<void()>;
    Store db;
    QString folder="Inbox", kind="Messages", script,drive;
    QString sessionScript="/opt/k4-pat/session.py";
    QWidget *page=nullptr;
    QVBoxLayout *root,*body;
    bool busy=false,live=false;
    QString station="N0ABC";
    QSize headerKeySize;
    Obj gatewayReturn;
    explicit Panel(QString dir, QString worker, QWidget *parent=nullptr,bool onRadio=false,
                   QString engine="/opt/k4-pat/k4-engine",QSize fnSize={113,58})
        :QWidget(parent),db(dir,onRadio,engine),script(worker),live(onRadio),
         headerKeySize(qMax(113,fnSize.width()),54) {
        setWindowTitle(live?"K4-Pat   /   Winlink":"K4-Pat   /   Winlink practice");
        setFixedSize(1024,600);
        setAttribute(Qt::WA_StyledBackground);
        setStyleSheet(R"(
        QWidget{background:#10161d;color:#edf3f9;font:17px 'DejaVu Sans','Segoe UI',sans-serif;}
        QPushButton{background:#24313e;border:1px solid #435466;border-radius:5px;padding:0 12px;font-weight:600;min-height:43px;}
        QPushButton:pressed{background:#375778;}
        QPushButton:focus{border:2px solid #fbc35c;}
        QPushButton:disabled{color:#718491;background:#19222b;border-color:#28343f;}
        QPushButton[role=primary]{background:#68d6ff;color:#051621;border-color:#68d6ff;}
        QPushButton[role=setupTab]{text-align:left;background:#1a2938;border-color:#3a5368;}
        QPushButton[role=setupTab]:checked{background:#22536c;border-color:#79dccc;color:white;}
        QPushButton[role=setupTab]:pressed{background:#315b73;}
        QPushButton[role=primary]:disabled,QPushButton[role=danger]:disabled{background:#24313e;color:#9dadbd;border-color:#435466;}
        QLabel[role=setupTitle]{font: bold 30px sans-serif;color:#ffda45;}
        QPushButton[role=selected]{background:#164764;color:#a7e7ff;border-color:#48b5e6;}
        QPushButton[role=danger]{background:#59292b;color:#ffbfba;border-color:#aa5250;}
        QPushButton[role=nav]{text-align:left;}
        QLabel[role=brand]{color:#65d7ff;font-size:23px;font-weight:700;}
        QLabel[role=inboxSender]{color:#65d7ff;font-size:16px;font-weight:normal;}
        QLabel[role=unreadSubject]{font-weight:bold;}
        QLabel[role=readSubject]{font-weight:normal;}
        QLabel[role=title]{font-size:24px;font-weight:600;}
        QLabel[role=dim]{color:#acc1d1;font-size:16px;}
        QLabel[role=gold]{color:#ffca69;font-weight:600;}
        QLabel[role=note]{color:#8de8bd;font-size:16px;}
        QLineEdit,QPlainTextEdit,QComboBox,QListWidget{background:#18222d;border:1px solid #35495c;border-radius:5px;padding:7px;selection-background-color:#145878;}
        QComboBox,QLineEdit{min-height:29px;}
        /* Both controls reach 60px including their padding and borders. */
        #passwordKeyboard QLineEdit{min-height:44px;font:22px sans-serif;background:#101e2a;border:1px solid #526a7e;}
        #passwordKeyboard QLineEdit:focus{border-color:#78dfbc;}
        #passwordKeyboard QPushButton#passwordVisibility,#passwordKeyboard QPushButton#k4PasswordClear{min-height:58px;}
        QComboBox QAbstractItemView::item{min-height:42px;}
        QScrollBar:vertical{width:24px;background:#172431;}
        QScrollBar::handle:vertical{background:#506579;min-height:40px;}
        QListWidget::item{padding:9px;border-bottom:1px solid #334556;}
        QListWidget#inboxList::item{padding:0 9px;}
        QListWidget::item:selected{background:#1c4a62;color:white;}
        QProgressBar{height:16px;background:#293946;border:0;}
        QProgressBar::chunk{background:#67d5fa;}
        QCheckBox{spacing:12px;min-height:45px;font-weight:bold;}
        QCheckBox::indicator{width:34px;height:34px;border:none;background:transparent;}
        )");
        root=new QVBoxLayout(this);
        root->setContentsMargins(0,0,0,0);
        if(!db.error.isEmpty()){start("Mailbox unavailable",[this]{close();});label(body,db.error);body->addStretch();}
        else home();
        if(live && db.error.isEmpty() && dir=="/var/local/k4-pat/panel"){
            prepareData({},[](Obj){});
            propScript="/opt/k4-pat/propagation.py";
            auto sweep=new QTimer(this);
            connect(sweep,&QTimer::timeout,this,[this]{if(!busy)propTask(this,"cleanup",{},[](Obj){});});
            sweep->start(3600000);
            propTask(this,"cleanup",{},[](Obj){});
        }
    }
    void closeEvent(QCloseEvent *e) override {
        if(busy) e->ignore(); else QWidget::closeEvent(e);
    }
    static QHBoxLayout *line(QBoxLayout *layout) {
        auto h=new QHBoxLayout; h->setSpacing(8); layout->addLayout(h);return h;
    }
    static QLabel *label(QBoxLayout *layout,QString text,QString role="",int stretch=0) {
        auto l=new QLabel(text); l->setTextFormat(Qt::PlainText); l->setProperty("role",role);
        l->setMinimumWidth(0);
        layout->addWidget(l,stretch); return l;
    }
    static QPushButton *button(QBoxLayout *layout,QString text,Action f,QString role="",int stretch=0) {
        auto b=new QPushButton(text);
        b->setProperty("role",role);
        b->setAutoDefault(false);
        layout->addWidget(b,stretch);
        if(f)QObject::connect(b,&QPushButton::clicked,b,[f]{f();});
        return b;
    }
    // Qt positions a combo popup against the screen edges, outside the page
    // layout. Move its window as a unit to keep every row touchable.
    class PanelChoice final : public QComboBox {
        QWidget *panel;
    public:
        explicit PanelChoice(QWidget *owner):panel(owner){}
        void showPopup() override {
            QComboBox::showPopup();
            auto popup=view()->window();
            if(!popup->isVisible() || popup==window())return;
            const auto safe=QRect(panel->mapToGlobal(QPoint()),panel->size()).marginsRemoved(panelInsets());
            auto bounds=popup->frameGeometry();
            if(bounds.right()>safe.right())bounds.moveRight(safe.right());
            if(bounds.bottom()>safe.bottom())bounds.moveBottom(safe.bottom());
            if(bounds.left()<safe.left())bounds.moveLeft(safe.left());
            if(bounds.top()<safe.top())bounds.moveTop(safe.top());
            if(bounds.topLeft()!=popup->frameGeometry().topLeft())popup->move(bounds.topLeft());
        }
    };
    QComboBox *choice(QBoxLayout *layout,QStringList items,QString current="") {
        auto c=new PanelChoice(this); c->addItems(items); c->setCurrentText(current);
        c->setView(new QListView); c->setMinimumContentsLength(4);
        layout->addWidget(c,1);return c;
    }
    static QLineEdit *field(QBoxLayout *l,QString text,QString hint) {
        auto e=new QLineEdit(text);e->setPlaceholderText(hint);l->addWidget(e,1);return e;
    }
    // The bezel masks the edges of the 1024 x 600 LCD. Inset the layout
    // itself so the painted controls and their touch targets move together.
    static QMargins panelInsets() { return QMargins(22,36,22,24); }
    void newPage() {
        stopForecast();
        if(page){ root->removeWidget(page);page->hide();page->deleteLater(); }
        page=new QWidget;root->addWidget(page);body=new QVBoxLayout(page);
        body->setContentsMargins(panelInsets());
        body->setSpacing(9);
    }
    QPushButton *headerKey(QBoxLayout *top,bool settings,Action action){
        auto key=button(top,settings?"SETUP":"Back",action);
        key->setObjectName(settings?"k4WinlinkSetup":"k4SetupBack");
        key->setFixedSize(headerKeySize);
        // Qt applies the page's min-height at polish time, after setFixedSize.
        // The content height excludes the 5px padding and 1px border on both sides.
        key->setStyleSheet(QString("QPushButton{font:bold 17px sans-serif;color:%2;background:#1a2938;"
                            "border:1px solid #3a5368;border-radius:5px;padding:5px 9px;min-height:%1px;}"
                            "QPushButton:pressed{background:#315b73;} QPushButton:disabled{color:#8493a1;background:#141d27;}")
                            .arg(headerKeySize.height()-12).arg(settings?"#ffc400":"#e4edf3"));
        if(!settings)top->addSpacing(10);
        return key;
    }
    QPushButton *start(QString title,Action back={},bool withSetup=false,QString transport={}) {
        newPage();
        auto h=line(body);
        if(back)headerKey(h,false,back);
        label(h,"K4-PAT","brand"); label(h," / ","dim"); label(h,title,"title",1);
        label(h,live?"PAT   •   "+(transport.isEmpty()?hfMode():transport):"PRACTICE   •   NO RF","gold");
        label(h,"    "+str(db.state,"call")+"   "+str(db.state,"grid"),"dim");
        auto settings=withSetup?headerKey(h,true,{}):nullptr;
        auto divider=new QFrame;divider->setFixedHeight(1);
        divider->setStyleSheet("background:#344657;");body->addWidget(divider);
        page->show();
        return settings;
    }
    void info(QString text,Action back={}) {
        start("Winlink");body->addStretch();
        auto l=label(body,text,"title");l->setWordWrap(true); l->setAlignment(Qt::AlignCenter);
        body->addStretch();
        button(body,"Done",back ? back : Action([this]{home();}),"primary");
    }
    bool save(Obj next) {
        if(db.save(next))return true;
        info("Could not save. Local files were left unchanged. Check available space.");return false;
    }
    void home(QString msg="") {
        bool logs=kind=="Logs";
        auto all=db.rows(kind), rows=subset(all,logs?QString():folder);
        const QString title=logs?"Session logs":"Winlink";
        if(live){
            auto settings=start(title,[this]{close();},true);
            connect(settings,&QPushButton::clicked,page,[this]{openSetup();});
        }else start(title);
        auto header=line(body);
        button(header,"Compose",[this]{compose();},"primary");
        button(header,"Mailbox",[this]{kind="Messages";home();},logs?"":"selected");
        button(header,"Logs",[this]{kind="Logs";home();},logs?"selected":"");
        button(header,"Contacts",[this]{contacts();});
        if(live)button(header,"Telnet",[this]{reviewPat(true,true,true);});
        header->addStretch();
        // The desktop practice app has no Fn tray.
        if(!live){
            button(header,"Setup",[this]{setup();});
            button(header,"Exit",[this]{close();});
        }
        auto mid=line(body);body->setStretch(body->count()-1,1);
        if(!logs) {
            auto side=new QVBoxLayout;side->setSpacing(8);mid->addLayout(side);
            for(auto name:QStringList{"Inbox","Outbox","Drafts","Sent","Trash"}) {
                auto b=button(side,name+"   "+QString::number(subset(all,name).size()),
                    [this,name]{folder=name;home();},folder==name?"selected":"nav");
                b->setFixedSize(164,53);
            }
            side->addStretch();
        }
        auto right=new QVBoxLayout;mid->addLayout(right,1);
        auto top=line(right);
        label(top,(logs?"Completed sessions":folder)+QString("   /   %1").arg(rows.size()),"gold",1);
        label(top,"UTC","dim");
        auto list=new QListWidget;list->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        if(!logs && folder=="Inbox")list->setObjectName("inboxList");
        list->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
        right->addWidget(list,1);
        for(auto v:rows) {
            auto o=v.toObject();
            bool received=folder=="Inbox" || (folder=="Trash" && Store::restoreFolder(o)=="Inbox");
            QString who=str(o,logs?"station":(received?"from":"to"));
            QString what=logs?str(o,"mode")+"    "+str(o,"status"):str(o,"subject");
            if(what.isEmpty()) what="(no subject)";
            bool attached=!o["files"].toArray().isEmpty();
            auto item=new QListWidgetItem(list);item->setSizeHint(QSize(0,62));
            auto w=new QWidget;w->setAttribute(Qt::WA_TransparentForMouseEvents);
            w->setStyleSheet("background:transparent");
            auto r=new QHBoxLayout(w);
            if(!logs && folder=="Inbox"){
                r->setContentsMargins(10,5,10,5);
                auto lines=new QVBoxLayout;
                lines->setSpacing(2);
                r->addLayout(lines,1);
                lines->addWidget(new InboxLine(what,o["read"].toBool()?"readSubject":"unreadSubject"));
                lines->addWidget(new InboxLine(who,"inboxSender"));
                if(attached)label(r,"[file]","dim");
            }else{
                label(r,who,"brand")->setFixedWidth(145);
                label(r,attached?what+"   [file]":what,"",1);
            }
            label(r,str(o,"time").mid(5,11),"dim");
            list->setItemWidget(item,w);
        }
        if(rows.isEmpty()) { auto empty=new QListWidgetItem(logs?"No sessions recorded.":"This folder is empty.",list);empty->setFlags(Qt::NoItemFlags); }
        auto open=[this,rows,list](QListWidgetItem *i){int n=list->row(i);if(n>=0 && n<rows.size()) detail(rows.at(n).toObject());};
        connect(list,&QListWidget::itemClicked,page,open);
        connect(list,&QListWidget::itemActivated,page,open);
        auto footer=line(body);
        button(footer,"Front USB",[this]{usb();});
        button(footer,"Manage",[this]{manage();});
        if(!logs && folder=="Trash")
            button(footer,"Delete All",[this,rows]{confirm(rows,"All messages in Trash");},"danger")
                ->setEnabled(!rows.isEmpty());
        auto l=label(footer,msg.isEmpty()?(live?"On-radio mailbox":"Local practice data"):msg,msg.isEmpty()?"dim":"note",1);
        l->setWordWrap(true);
        button(footer,QString("Send / Receive   ·   %1").arg(subset(db.rows("Messages"),"Outbox").size()),
               [this]{connectPage();},"primary");
    }
    void detail(Obj o) {
        bool logs=kind=="Logs";
        bool trash=!logs && str(o,"folder")=="Trash";
        bool readFailed=false;
        if(!logs && str(o,"folder")=="Inbox" && !o["read"].toBool()){
            auto messages=db.rows("Messages");
            for(int i=0;i<messages.size();++i){
                auto current=messages.at(i).toObject();
                if(current["id"]!=o["id"] || str(current,"folder")!="Inbox")continue;
                if(!current["read"].toBool()){
                    current["read"]=true;
                    messages[i]=current;
                    auto next=db.state;
                    next["Messages"]=messages;
                    readFailed=!db.save(next);
                }
                if(!readFailed)o=current;
                break;
            }
        }
        start(logs?"Session details":trash?"Trash":"Message",[this]{home();});
        if(readFailed)label(body,"Could not save read status. This message will stay unread.","gold");
        label(body,logs?str(o,"station")+"   /   "+str(o,"mode")+"   /   "+str(o,"status"):str(o,"subject"),"gold");
        label(body,(logs?"":str(o,"from")+"   →   "+str(o,"to")+"     ")+str(o,"time")+" UTC","dim");
        if(!str(o,"cc").isEmpty()) label(body,"Cc   "+str(o,"cc"),"dim");
        if(trash && str(o,"trashFrom")=="Outbox")
            label(body,"Restore saves this message in Drafts. Queue it again to send it.","note");
        auto text=new QPlainTextEdit(str(o,"body"));text->setReadOnly(true);body->addWidget(text,1);
        auto files=o["files"].toArray();
        if(!files.isEmpty())body->addWidget(new InboxLine("Attached   "+fileSummary(files),"dim"));
        auto bar=line(body);
        if(trash){
            auto destination=Store::restoreFolder(o);
            button(bar,"Restore to "+destination,[=]{
                auto next=db.state;
                next["Messages"]=Store::moveTrash(db.rows("Messages"),Rows{o},true);
                if(save(next)){folder=destination;home("Restored to "+destination);}
            },"primary");
        }else if(!logs && (folder=="Drafts" || folder=="Outbox"))
            button(bar,"Edit",[this,o]{compose(o);},"primary");
        else if(!logs){
            button(bar,"Reply",[=]{compose(respond(o,false,false));},"primary");
            button(bar,"Reply All",[=]{compose(respond(o,true,false));});
            button(bar,"Forward",[=]{compose(respond(o,false,true));});
            if(formType(o)=="ICS213")button(bar,"213 Reply",[=]{reply213(o);});
        }
        bar->addStretch();
        if(!files.isEmpty())button(bar,"Save attachment",[=]{attachmentView(o,false);});
        button(bar,files.isEmpty()?"Export to Front USB":"Export message",[this,o]{usb(Rows{o});});
        button(bar,logs?"Delete":trash?"Delete Permanently":"Move to Trash",
               [=]{confirm(Rows{o},logs?str(o,"time"):str(o,"subject"));},logs||trash?"danger":"");
    }
    void manage() {
        start("Manage "+kind.toLower());
        label(body,"Only local "+kind.toLower()+" are affected. USB backups stay intact.","dim");
        body->addStretch();
        auto all=db.rows(kind);
        if(kind=="Messages") {
            auto selected=subset(all,folder);
            if(folder=="Trash"){
                button(body,QString("Empty Trash   (%1)").arg(selected.size()),[=]{confirm(selected,"Trash");},"danger")->setEnabled(!selected.isEmpty());
            }else{
                Rows active;
                for(auto v:all)if(str(v.toObject(),"folder")!="Trash")active.append(v);
                button(body,QString("Move %1 to Trash   (%2)").arg(folder).arg(selected.size()),[=]{confirm(selected,folder);})->setEnabled(!selected.isEmpty());
                button(body,QString("Move All Messages to Trash   (%1)").arg(active.size()),[=]{confirm(active,"All Messages");})->setEnabled(!active.isEmpty());
            }
        }else button(body,QString("Delete All Logs   (%1)").arg(all.size()),[=]{confirm(all,"All Logs");},"danger")->setEnabled(!all.isEmpty());
        body->addStretch();button(body,"Cancel",[this]{home();})->setFocus();
    }
    void confirm(Rows rows,QString scope,bool exported=false) {
        if(rows.isEmpty() || busy)return;
        const bool logs=kind=="Logs";
        const bool permanent=logs || folder=="Trash";
        // Export First returns here too. Only Trash rows can be purged as mail.
        if(!logs && subset(rows,"Trash").size()!=(permanent?rows.size():0))return;
        start(permanent?"Confirm permanent deletion":"Move to Trash");
        body->addStretch();
        label(body,scope.isEmpty()?"(no subject)":scope,"title")->setWordWrap(true);
        int pending=subset(rows,"Outbox").size()+subset(rows,"Drafts").size();
        auto noun=logs?QString("session"):QString("message");
        label(body,QString(permanent?"Permanently delete %1 local %2?":"Move %1 %2 to Trash?")
              .arg(rows.size()).arg(noun+(rows.size()==1?"":"s")),"gold");
        if(pending) label(body,QString("Includes %1 unsent message%2.").arg(pending).arg(pending==1?"":"s"),"gold");
        if(!permanent && scope=="All Messages")label(body,"Includes Inbox, Outbox, Drafts and Sent. Existing Trash stays intact.");
        label(body,permanent?"This cannot be undone. USB backups stay intact.":
              "You can restore messages from Trash. Outbox messages restore to Drafts.","dim");
        if(exported)label(body,"USB backup verified.","note");
        body->addStretch();auto r=line(body);
        button(r,"Cancel",[this]{home();})->setFocus();r->addStretch();
        if(!exported)button(r,"Export First",[=]{usb(rows,scope.isEmpty()?"(no subject)":scope);});
        button(r,permanent?"Delete Permanently":"Move to Trash",[=]{
            auto next=db.state;
            next[kind]=permanent?Store::without(db.rows(kind),rows):Store::moveTrash(db.rows(kind),rows,false);
            if(save(next))home(QString(permanent?"Deleted %1 item(s)":"Moved %1 to Trash").arg(rows.size()));
        },permanent?"danger":"primary");
    }

    // Draw the icon locally. The K4 system fonts do not need an eye glyph.
    static QIcon eyeIcon(bool revealed) {
        QPixmap image(30,24); image.fill(Qt::transparent);
        QPainter painter(&image);
        painter.setRenderHint(QPainter::Antialiasing);
        QColor color(revealed?"#68d6ff":"#edf3f9");
        painter.setPen(QPen(color,2.2,Qt::SolidLine,Qt::RoundCap,Qt::RoundJoin));
        QPainterPath lid;
        lid.moveTo(2,12);
        lid.cubicTo(9,1,21,1,28,12);
        lid.cubicTo(21,23,9,23,2,12);
        painter.drawPath(lid);
        painter.drawEllipse(QPointF(15,12),3.6,3.6);
        if(revealed)painter.drawLine(5,2,25,22);
        painter.end();
        return QIcon(image);
    }
    static QPushButton *addEye(QBoxLayout *row,QLineEdit *entry) {
        entry->setObjectName("winlinkPassword");
        entry->setContextMenuPolicy(Qt::NoContextMenu);
        entry->setDragEnabled(false);
        auto eye=new QPushButton;
        eye->setObjectName("passwordVisibility");
        eye->setCheckable(true);eye->setAutoDefault(false);
        eye->setFocusPolicy(Qt::NoFocus);
        eye->setIconSize(QSize(30,24));eye->setFixedWidth(116);
        row->addWidget(eye);
        auto timeout=new QTimer(eye);
        timeout->setSingleShot(true);timeout->setInterval(20000);
        auto toggle=[=](bool visible){
            entry->setEchoMode(visible?QLineEdit::Normal:QLineEdit::Password);
            entry->setInputMethodHints(entry->inputMethodHints()|Qt::ImhSensitiveData|Qt::ImhNoPredictiveText|Qt::ImhNoAutoUppercase);
            eye->setText(visible?"Hide":"Show");
            eye->setAccessibleName(visible?"Hide password":"Show password");
            eye->setIcon(eyeIcon(visible));
            if(visible)timeout->start();else timeout->stop();
        };
        toggle(false);
        connect(eye,&QPushButton::toggled,entry,toggle);
        connect(eye,&QPushButton::clicked,entry,[=]{entry->setFocus();});
        connect(timeout,&QTimer::timeout,eye,[=]{eye->setChecked(false);});
        connect(entry,&QLineEdit::textChanged,eye,[=](const QString &text){
            if(text.isEmpty())eye->setChecked(false);
            else if(eye->isChecked())timeout->start();
        });
        return eye;
    }
    struct PasswordEditor {QWidget *box;QLineEdit *entry;QPushButton *eye;};
    PasswordEditor passwordEditor(QBoxLayout *parent,QString hint) {
        auto box=new QWidget;
        box->setObjectName("passwordKeyboard");
        auto layout=new QVBoxLayout(box);
        layout->setContentsMargins(0,0,0,0);
        layout->setSpacing(10);
        auto row=line(layout);
        auto entry=field(row,"",hint);
        auto eye=addEye(row,entry);
        auto clear=button(row,"Clear",[=]{entry->setText(QString());entry->setFocus();});
        clear->setFocusPolicy(Qt::NoFocus);
        clear->setObjectName("k4PasswordClear");
        clear->setEnabled(false);
        connect(entry,&QLineEdit::textChanged,clear,[=](QString text){clear->setEnabled(!text.isEmpty());});
        layout->addWidget(new PasswordKeys(entry));
        parent->addWidget(box);
        return {box,entry,eye};
    }
    void composeKeyboard(QString name,QLineEdit *field,QPlainTextEdit *area=nullptr){
        auto overlay=new QWidget(page);
        overlay->setObjectName("composeKeyboard");
        overlay->setGeometry(page->rect());
        overlay->setAttribute(Qt::WA_StyledBackground);
        auto box=new QVBoxLayout(overlay);
        box->setContentsMargins(panelInsets());
        box->setSpacing(10);
        auto bar=line(box);
        auto finish=[=]{overlay->hide();overlay->deleteLater();};
        button(bar,"Cancel",finish)->setFixedWidth(120);
        label(bar,"Compose   /   "+name,"title",1)->setAlignment(Qt::AlignCenter);
        auto input=new QPlainTextEdit(field?field->text():area->toPlainText());
        input->setPlaceholderText(field?field->placeholderText():area->placeholderText());
        input->setStyleSheet("font-size:20px;padding:10px;");
        // The Qt scroll area hint can otherwise force the last key row
        // below the bottom inset. Give all spare space to the editor.
        input->setSizePolicy(QSizePolicy::Expanding,QSizePolicy::Ignored);
        input->setMinimumHeight(90);
        box->addWidget(input,1);
        auto cursor=input->textCursor();
        if(field && field->hasSelectedText()){
            cursor.setPosition(field->selectionStart());
            cursor.setPosition(field->selectionStart()+field->selectedText().size(),QTextCursor::KeepAnchor);
        }else if(area && (area->textCursor().hasSelection() || area->property("keepCursor").toBool())){
            cursor.setPosition(area->textCursor().anchor());
            cursor.setPosition(area->textCursor().position(),QTextCursor::KeepAnchor);
        }else cursor.movePosition(QTextCursor::End);
        input->setTextCursor(cursor);
        box->addWidget(new ComposeKeys(input,area!=nullptr));
        button(bar,"Done",[=]{
            auto pos=input->textCursor().position();
            if(field){
                field->setText(input->toPlainText().replace('\n',' '));
                field->setCursorPosition(pos);
            }else{
                area->setPlainText(input->toPlainText());
                auto c=area->textCursor();c.setPosition(pos);area->setTextCursor(c);
            }
            finish();
        },"primary")->setFixedWidth(120);
        overlay->show();overlay->raise();input->setFocus();input->ensureCursorVisible();
    }
    void keyboard(QLineEdit *field) {
        auto overlay=new QWidget(page);overlay->setGeometry(rect());
        overlay->setAttribute(Qt::WA_StyledBackground);
        auto box=new QVBoxLayout(overlay);
        box->setContentsMargins(panelInsets());
        // The review page uses the same password keypad with a temporary field.
        if(field->objectName()=="winlinkPassword"){
            box->addStretch();
            auto editor=passwordEditor(box,"Enter your Winlink password");
            editor.entry->setText(field->text());
            auto finish=[=]{
                editor.entry->setText(QString());
                overlay->hide();overlay->deleteLater();
            };
            auto bar=line(box);
            button(bar,"Cancel",finish);
            bar->addStretch();
            button(bar,"Done",[=]{field->setText(editor.entry->text());finish();},"primary");
            overlay->show();overlay->raise();editor.entry->setFocus();
            return;
        }
        auto input=new QPlainTextEdit(field->text());
        box->addWidget(input,1);input->moveCursor(QTextCursor::End);
        for(QString chars:QStringList{"1234567890-=","qwertyuiop[]","asdfghjkl:;'", "zxcvbnm,.?!@", "/_+()#%&*<>\"","$^~{}|\\`"}) {
            auto row=line(box);
            for(QChar c:chars){
                auto key=button(row,c=='&'?"&&":QString(c),[=]{
                    auto value=overlay->property("shift").toBool()?QString(c.toUpper()):QString(c);
                    input->insertPlainText(value);input->setFocus();
                },"",1);
                key->setProperty("letter",c.isLetter());
            }
        }
        auto r=line(box);
        button(r,"Cancel",[=]{overlay->hide();overlay->deleteLater();});
        button(r,"Caps",[=]{
            bool upper=!overlay->property("shift").toBool();overlay->setProperty("shift",upper);
            for(auto b:overlay->findChildren<QPushButton*>()) if(b->property("letter").toBool())
                b->setText(upper?b->text().toUpper():b->text().toLower());
        });
        button(r,"Space",[=]{input->insertPlainText(" ");},"",1);
        button(r,"Backspace",[=]{input->textCursor().deletePreviousChar();});
        button(r,"Done",[=]{
            field->setText(input->toPlainText().replace('\n',' '));
            overlay->hide();overlay->deleteLater();
        },"primary");
        overlay->show();overlay->raise();input->setFocus();
    }
    QLineEdit *editRow(QString name,QString value,QString hint,bool composing=false) {
        auto r=line(body);label(r,name,"dim")->setFixedWidth(85);
        auto e=field(r,value,hint);
        button(r,"Keys",[=]{if(composing)composeKeyboard(name,e);else keyboard(e);});
        return e;
    }
    QLineEdit *passwordRow(QString hint) {
        auto row=line(body);label(row,"Password","dim")->setFixedWidth(85);
        auto entry=field(row,"",hint);
        auto eye=addEye(row,entry);
        auto keys=button(row,"Keys",[=]{eye->setChecked(false);keyboard(entry);});
        keys->setObjectName("passwordKeys");
        return entry;
    }
    #include "attachments.inc"
    #include "correspondence.inc"
    #include "forms.inc"
    void compose(Obj o={}) {
        if(o.isEmpty())o=freshDraft();
        start("Compose");
        auto to=editRow("To",str(o,"to"),"Callsign or address",true);
        auto cc=editRow("Cc",str(o,"cc"),"Optional",true);
        auto subject=editRow("Subject",str(o,"subject"),"Subject",true);
        auto text=new QPlainTextEdit(str(o,"body"));text->setPlaceholderText("Write your message");body->addWidget(text,1);
        text->setProperty("keepCursor",true);
        const auto files=o["files"].toArray();
        auto snapshot=[=]{
            auto copy=o;
            copy["to"]=to->text();copy["cc"]=cc->text();copy["subject"]=subject->text();
            copy["body"]=text->toPlainText();return copy;
        };
        if(!files.isEmpty()){
            body->addWidget(new InboxLine(fileSummary(files),"dim"));
            if(totalBytes(files)>120000)
                label(body,"Large attachments. The compressed message may exceed Winlink’s 120 kB limit.","gold");
        }
        auto r=line(body);
        auto status=label(r,files.isEmpty()?"No attachments":"Files    •    "+estimate(totalBytes(files)),"note",1);
        button(r,"Attach",[=]{if(chooseDrive())browseFiles(snapshot());})->setEnabled(files.size()<5);
        button(r,QString("Files (%1)").arg(files.size()),[=]{attachmentView(snapshot(),true);})->setEnabled(!files.isEmpty());
        button(r,"Body keys",[=]{composeKeyboard("Message",nullptr,text);});
        auto store=[=](QString target) mutable {
            if(target=="Outbox" && to->text().trimmed().isEmpty()){status->setText("Enter a recipient first.");to->setFocus();return;}
            if(live && target=="Outbox" && (subject->text().trimmed().isEmpty() || text->toPlainText().trimmed().isEmpty() || str(db.state,"call").isEmpty())){
                status->setText("Check callsign, subject and body.");return;
            }
            o["to"]=to->text().trimmed();o["cc"]=cc->text();o["subject"]=subject->text();
            o["body"]=text->toPlainText();o["time"]=utc();o["folder"]=target;
            o["from"]=str(db.state,"call");
            auto all=Store::without(db.rows("Messages"),Rows{o});all.prepend(o);
            Obj next=db.state;next["Messages"]=all;
            if(!db.save(next)){status->setText("Save failed. Check disk.");return;}
            kind="Messages";folder=target; home(target=="Drafts"?"Draft saved":live?"Queued for Pat":"Queued for practice");
        };
        auto bar=line(body);
        button(bar,"Cancel",[this]{home();});
        button(bar,"Contacts",[=]{contacts(snapshot());});
        button(bar,"Forms",[=]{forms(snapshot());});
        bar->addStretch();
        button(bar,"Save Draft",[store]() mutable {store("Drafts");});
        button(bar,"Queue in Outbox",[store]() mutable {store("Outbox");},"primary");
        to->setFocus();
    }
    #include "setup.inc"
    #include "maintenance.inc"
    void stationSetup(QString message={}) {
        QLineEdit *call,*grid;
        QLabel *status=nullptr;
        if(live){
            // Keep all five keyboard rows visible inside the LCD bezel.
            body->setSpacing(3);
            auto identity=line(body);
            auto addField=[=](QString name,QString key){
                label(identity,name,"dim");
                auto e=field(identity,str(db.state,key),name);
                button(identity,"Keys",[=]{keyboard(e);});
                return e;
            };
            call=addField("Callsign","call");
            identity->addSpacing(12);
            grid=addField("Grid","grid");
        }else{
            call=editRow("Callsign",str(db.state,"call"),"Callsign");
            grid=editRow("Grid",str(db.state,"grid"),"Grid square");
        }
        QCheckBox *remember=nullptr;
        QLineEdit *password=nullptr;
        auto previous=str(db.state,"call");
        auto login=live?db.request({{"op","status"},{"call",previous}}):Obj{};
        bool saved=login["saved"].toBool();
        bool damaged=live && !login["ok"].toBool();
        if(live){
            auto options=line(body);
            remember=new PanelCheckBox("Remember Winlink Password");
            options->addWidget(remember,1);
            remember->setChecked(saved);
            auto forget=button(options,"Forget password",[=]{remember->setChecked(false);},"danger");
            forget->setVisible(saved || damaged);
            auto controls=passwordEditor(body,"");
            password=controls.entry;
            status=label(body,"","gold");
            auto refresh=[=]{
                bool keep=remember->isChecked();
                bool same=call->text().trimmed().toUpper()==previous;
                controls.box->setEnabled(keep);
                if(!keep){controls.eye->setChecked(false);password->setText(QString());}
                password->setPlaceholderText(!keep?"Ask at each connection":saved&&same?
                    "Saved on this K4. Type to replace.":"Enter your Winlink password");
                status->setText(keep?"Encrypted on this K4. Anyone using it can connect as this callsign.":
                    (saved || damaged)?"Save to forget the stored password. Cancel to keep it.":"Enter your password each time you connect.");
            };
            connect(remember,&QCheckBox::toggled,page,refresh);
            connect(call,&QLineEdit::textChanged,page,[=]{
                password->clear();remember->setChecked(false);refresh();
            });
            refresh();
            if(!message.isEmpty())status->setText(message);
            if(damaged)status->setText("Cannot read the saved password. Replace it or save to forget it.");
        }else{
            label(body,"Practice only. No Winlink passwords or radio credentials are used.","gold");
            body->addStretch();
            status=label(body,"Settings are saved on this device.","dim");
        }
        status->setWordWrap(true);
        auto r=line(body);button(r,"Cancel",[this]{leaveSetup();});r->addStretch();
        button(r,"Save",[=]{
            Obj next=db.state;
            QString id=call->text().trimmed().toUpper(), loc=grid->text().trimmed().toUpper();
            if(!QRegularExpression(live?"^(?=[A-Z0-9]*[0-9])(?=[A-Z0-9]*[A-Z])[A-Z0-9]{3,7}(-[0-9]{1,2})?$":"^[A-Z0-9/-]{3,12}$").match(id).hasMatch() ||
               !QRegularExpression("^[A-R]{2}[0-9]{2}([A-X]{2})?$").match(loc).hasMatch()){
                status->setText("Check callsign and grid square.");return;
            }
            if(live && id!=str(db.state,"call") && !subset(db.rows("Messages"),"Outbox").isEmpty()){
                status->setText("Move queued mail to Drafts before changing callsign.");return;
            }
            next["call"]=id;next["grid"]=loc;
            if(live && remember->isChecked() && password->text().isEmpty() && (!saved || id!=previous)){
                status->setText("Enter a password or turn off Remember Winlink Password.");return;
            }
            auto old=db.state;
            if(!db.save(next)){status->setText("Unable to save station settings.");return;}
            if(live){
                bool replace=remember->isChecked()&&!password->text().isEmpty();
                bool remove=!remember->isChecked()&&(saved || damaged);
                if(replace || remove){
                    Obj req{{"op",replace?"remember":"forget"},{"call",id}};
                    if(replace)req["password"]=password->text();
                    password->clear();
                    if(!db.request(req)["ok"].toBool()){
                        db.save(old);
                        info("Password update failed. Check station and password in Setup.",[this]{setup();});return;
                    }
                }
            }
            if(live)setup(Station,"Station saved");
            else home("Station saved");
        },"primary");
    }
    void connectPage(QString practiceBand="All bands",bool favoritesOnly=false) {
        if(live){hfPage({},true);return;}
        start("Send / Receive",[this]{home();});
        auto r=line(body);label(r,"Mode","dim");
        auto mode=choice(r,{"ARDOP","VARA HF","Telnet"},str(db.state,"mode"));
        auto bw=choice(r,{"500 Hz","1000 Hz","2000 Hz"});
        auto band=choice(r,{"All bands","80 m","40 m","20 m"},practiceBand);
        auto fav=button(r,"Favorites",[]{});fav->setCheckable(true);
        fav->setChecked(favoritesOnly);
        fav->setStyleSheet("QPushButton:checked{background:#164764;color:#a7e7ff;}");
        label(body,"Sample gateways     /     dial frequency     /     distance     /     bearing","dim");
        auto list=new QListWidget;body->addWidget(list,1);
        auto summary=label(body,"","gold");
        auto bar=line(body);
        auto star=button(bar,"Favorite",[]{});
        bar->addStretch();
        auto go=button(bar,"Connect",[]{},"primary");
        auto update=[=]{
            QString m=mode->currentText();bool net=m=="Telnet";
            bw->setVisible(!net);band->setVisible(!net);
            star->setVisible(!net);fav->setVisible(!net);
            list->clear();
            auto favorites=db.state["favorites"].toArray();
            QStringList rows{"N0ABC   |   40 m   |   7.0985 MHz   |   84 mi   |   125°",
                             "N0XYZ   |   20 m   |   14.1050 MHz   |   418 mi   |   170°",
                             "N0EMS   |   80 m   |   3.5920 MHz   |   105 mi   |   021°",
                             "N0RMS   |   40 m   |   7.1020 MHz   |   263 mi   |   083°"};
            if(net)rows=QStringList{"CMS   |   Internet session"};
            for(QString s:rows){
                QString id=s.section(' ',0,0);
                bool marked=favorites.contains(id);
                if(!net && ((fav->isChecked()&&!marked) || (band->currentIndex() && !s.contains(band->currentText()))
                   || (id=="N0EMS" && m!="ARDOP") || (id=="N0RMS" && m!="VARA HF")))continue;
                auto item=new QListWidgetItem((marked?"★   ":"     ")+s,list);
                item->setSizeHint(QSize(0,55));item->setData(Qt::UserRole,id);
                item->setData(Qt::UserRole+1,s.section('|',2,2).trimmed());
                if(id==station)list->setCurrentItem(item);
            }
            if(!list->currentItem()) list->setCurrentRow(0);
            go->setEnabled(list->count()>0);star->setEnabled(list->count()>0);
            summary->setText(list->count()?QString("%1 queued   •   Simulated connection only").arg(subset(db.rows("Messages"),"Outbox").size()):"No matching stations. Change the filters.");
        };
        connect(list,&QListWidget::currentRowChanged,page,[=](int i){
            if(i<0)return;
            QString id=list->item(i)->data(Qt::UserRole).toString();
            star->setText(db.state["favorites"].toArray().contains(id)?"Unfavorite":"Favorite");
        });
        connect(star,&QPushButton::clicked,page,[=]{
            station=list->currentItem()->data(Qt::UserRole).toString();
            Obj next=db.state;auto marks=next["favorites"].toArray();
            if(marks.contains(station)){for(int i=0;i<marks.size();++i)if(marks.at(i)==station){marks.removeAt(i);break;}}
            else marks.append(station);
            next["favorites"]=marks;if(save(next))update();
        });
        auto modeChanged=[=]{
            bw->clear();bw->addItems(mode->currentText()=="VARA HF"?QStringList{"500 Hz","2300 Hz","2750 Hz"}:QStringList{"500 Hz","1000 Hz","2000 Hz"});
            update();
        };
        connect(mode,&QComboBox::currentTextChanged,page,modeChanged);
        connect(band,&QComboBox::currentTextChanged,page,update);
        connect(fav,&QPushButton::clicked,page,update);
        connect(go,&QPushButton::clicked,page,[=]{
            auto selected=list->currentItem();if(!selected)return;
            station=selected->data(Qt::UserRole).toString();
            QString m=mode->currentText();
            QString details=m=="Telnet"?"Simulated Internet link":selected->data(Qt::UserRole+1).toString()+"   /   "+bw->currentText();
            auto next=db.state;next["mode"]=m;
            if(save(next))practice(station,m,details,band->currentText(),fav->isChecked());
        });
        modeChanged();
    }
    void practice(QString id,QString mode,QString details,QString band,bool favoritesOnly) {
        start("Practice session");busy=true;
        label(body,id+"    /    "+mode+"    /    "+details,"gold");
        auto text=new QPlainTextEdit;text->setReadOnly(true);body->addWidget(text,1);
        auto progress=new QProgressBar;progress->setTextVisible(false);body->addWidget(progress);
        auto timer=new QTimer(page);
        auto finish=[=](bool success){
            timer->stop();busy=false;Obj next=db.state;Rows updated;
            for(auto v:db.rows("Messages")){
                auto o=v.toObject();
                if(success && str(o,"folder")=="Outbox") {o["folder"]="Sent";o["time"]=utc();}
                updated.append(o);
            }
            if(success)updated.prepend(mail("Inbox",id,str(next,"call"),"Practice delivery report",
                "Simulated mailbox check completed. No messages were sent over RF or the Internet."));
            next["Messages"]=updated;
            auto logs=db.rows("Logs");
            logs.prepend(logEntry(id,mode,success?"Practice complete":"Aborted",details+"\n"+text->toPlainText()+(success?"":"\nAborted")));
            next["Logs"]=logs;
            if(!save(next))return;
            if(!success){connectPage(band,favoritesOnly);return;}
            kind="Logs";home("Practice complete · No RF");
        };
        button(body,"Abort",[=]{finish(false);},"danger");
        const QStringList steps{"Opening simulated "+mode+" link","Connected to "+id,
            QString("Exchanging %1 queued message(s)").arg(subset(db.rows("Messages"),"Outbox").size()),
            "Receiving practice report","Disconnected"};
        progress->setRange(0,steps.size());progress->setValue(0);
        connect(timer,&QTimer::timeout,page,[=]{
            int n=progress->value();
            if(n==steps.size()){finish(true);return;}
            text->appendPlainText(utc()+"    "+steps[n]);progress->setValue(n+1);
        });
        timer->start(750);
    }


    #include "propagation.inc"
    #include "pat_session.inc"
    void request(Obj req,std::function<void(Obj)> done,std::function<void(QString)> failed={}) {
        busy=true;req["kind"]=kind;
        start("Front USB");body->addStretch();
        label(body,"Checking and transferring data. Leave the drive connected.","gold");
        auto bar=new QProgressBar;bar->setRange(0,0);body->addWidget(bar);body->addStretch();
        auto proc=new QProcess(page);
        auto fail=[this,failed](QString error){
            busy=false;
            if(failed){failed(error);return;}
            if(!live)drive.clear();
            info("USB operation stopped\n"+error+"\nLocal records are unchanged.");
        };
        connect(proc,&QProcess::errorOccurred,page,[=](QProcess::ProcessError err){
            if(err==QProcess::FailedToStart)fail("Cannot start Python USB helper.");
        });
        connect(proc,qOverload<int,QProcess::ExitStatus>(&QProcess::finished),page,[=](int code,QProcess::ExitStatus){
            busy=false;
            auto reply=QJsonDocument::fromJson(proc->readAllStandardOutput()).object();
            if(code || reply.isEmpty())fail("Helper failed. Check the drive.");
            else if(reply.contains("error"))fail(str(reply,"error"));
            else done(reply);
        });
        QStringList args{script};
        if(!drive.isEmpty())args<<drive;
#ifdef Q_OS_WIN
        proc->start("python",args);
#else
        if(live) startWorker(proc,"/usr/bin/python3",QStringList{"-E","-s","-B"}+args);
        else proc->start("/usr/bin/python3",args);
#endif
        proc->write(QJsonDocument(req).toJson(QJsonDocument::Compact));proc->closeWriteChannel();
    }
    void usb(Rows selected={}, QString after="") {
        if(!chooseDrive())return;
        request({{"action","probe"}},[=](Obj probe){
            start("Front USB   /   "+kind);
            label(body,QString("%1     •     %2 MiB free").arg(str(probe,"name")).arg(qint64(probe["free"].toDouble()/1048576)),"gold");
            auto token=str(probe,"token");
            auto write=[=](Rows rows){
                request({{"action","export"},{"rows",rows},{"token",token}},[=](Obj response){
                    QString result=QString("Verified %1 item(s)\nK4-Pat/%2/%3\n").arg(rows.size()).arg(kind,str(response,"file"));
                    result+=drive.isEmpty()?"Safe to remove the drive.":"Transfer complete. Eject removable media using the OS.";
                    info(result,[=]{if(after.isEmpty())home();else confirm(rows,after,true);});
                });
            };
            auto all=db.rows(kind);
            if(selected.isEmpty()){
                auto exp=line(body);
                button(exp,"Export All "+kind,[=]{write(all);},"primary")->setEnabled(!all.isEmpty());
                if(kind=="Messages"){
                    auto current=subset(all,folder);
                    button(exp,"Export "+folder,[=]{write(current);})->setEnabled(!current.isEmpty());
                }
                label(body,"Import a dated backup   /   newest first","dim");
                auto files=new QListWidget;body->addWidget(files,1);
                for(auto v:probe["backups"].toArray()) files->addItem(v.toString());
                if(files->count())files->setCurrentRow(0);
                else label(body,"No backups found for "+kind.toLower()+".","dim");
                button(body,"Preview Import",[=]{
                    if(files->currentItem())request({{"action","read"},{"token",token},{"file",files->currentItem()->text()}},
                        [this](Obj reply){preview(reply["rows"].toArray());});
                })->setEnabled(files->count()>0);
            } else {
                body->addStretch();label(body,QString("Back up %1 item(s) to K4-Pat/%2").arg(selected.size()).arg(kind));
                button(body,"Export to Front USB",[=]{write(selected);},"primary");body->addStretch();
            }
            auto r=line(body);
            button(r,"Cancel",[this]{home();});r->addStretch();
            if(!live)button(r,"Change folder",[=]{drive.clear();usb(selected,after);});
            button(r,"Refresh",[=]{usb(selected,after);});
        });
    }
    void preview(Rows rows) {
        auto p=db.preview(kind,rows);
        start("Import "+kind.toLower());
        label(body,QString("%1 new    /    %2 duplicates skipped    /    %3 conflicts kept local").arg(p.fresh.size()).arg(p.duplicates).arg(p.conflicts),"gold");
        if(p.held)label(body,QString("%1 Outbox item(s) will go to Drafts for review.").arg(p.held),"dim");
        auto list=new QListWidget;body->addWidget(list,1);
        for(auto v:p.fresh){
            auto o=v.toObject();
            auto item=new QListWidgetItem(str(o,"time")+"    "+(kind=="Logs"?str(o,"station")+"   "+str(o,"mode"):str(o,"folder")+"   "+str(o,"subject")),list);
            item->setSizeHint(QSize(0,47));
        }
        auto bar=line(body);
        button(bar,"Cancel",[this]{home();});bar->addStretch();
        auto restore=[=](Rows chosen){
            auto all=db.rows(kind);for(auto v:chosen)all.append(v);
            Obj next=db.state;next[kind]=all;
            if(save(next))home(QString("Imported %1 item(s)").arg(chosen.size()));
        };
        auto one=button(bar,"Import Selected",[=]{if(list->currentRow()>=0)restore(Rows{p.fresh.at(list->currentRow())});});
        one->setEnabled(false);
        connect(list,&QListWidget::currentRowChanged,page,[=](int i){one->setEnabled(i>=0);});
        button(bar,"Import All",[=]{restore(p.fresh);},"primary")->setEnabled(!p.fresh.isEmpty());
    }
};

