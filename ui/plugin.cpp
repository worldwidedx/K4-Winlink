#include "panel.h"
#include "fnapp.h"
#include <QtGui/QGenericPlugin>

namespace {
class WinlinkButton final : public QPushButton {
    QPointer<QWidget> fn;
    QPointer<QWidget> factoryKey;
    QPointer<Panel> panel;
public:
    WinlinkButton(QWidget *tray, QWidget *row, QWidget *key)
        : QPushButton("Winlink", row), fn(tray), factoryKey(key) {
        setObjectName("k4PatButton");
        setAccessibleDescription("Open the Winlink mailbox");
        setFont(key->font());
        setStyleSheet(key->styleSheet());
        connect(this,&QPushButton::clicked,this,&WinlinkButton::openPanel);
    }

protected:
    void paintEvent(QPaintEvent *event) override {
        // KUI draws the tap label separately from the styled button face.
        // Read its properties at paint time, just like the adjacent FT8 key.
        if (!factoryKey) return QPushButton::paintEvent(event);
        const auto fontProperty = factoryKey->property("actionFont");
        const auto color = factoryKey->property("actionColor").value<QColor>();

        QStyleOptionButton face;
        initStyleOption(&face);
        face.text.clear();
        QStylePainter painter(this);
        painter.drawControl(QStyle::CE_PushButton, face);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setPen(color.isValid()?color:palette().buttonText().color());
        QFont font = fontProperty.canConvert<QFont>()?fontProperty.value<QFont>():factoryKey->font();
        font.setWeight(font.resolve(factoryKey->font()).weight());
        const int labelWidth = QFontMetrics(font).horizontalAdvance(text());
        if (labelWidth > width()-6 && labelWidth > 0)
            font.setPixelSize(qMax(12, QFontInfo(font).pixelSize()*(width()-6)/labelWidth));
        painter.setFont(font);
        const int alignment=Qt::AlignCenter | Qt::TextSingleLine | Qt::TextDontClip;
        painter.drawText(rect(),alignment,text());
    }

private:
    void openPanel() {
        if(panel || !isVisible() || !fn || !fn->isVisible())return;
        auto win=fn->window();
        panel=new Panel("/var/local/k4-pat/panel","/opt/k4-pat/transfer.py",win,true,
                        "/opt/k4-pat/k4-engine",factoryKey?factoryKey->size():size());
        panel->setWindowFlags(Qt::Tool|Qt::FramelessWindowHint);
        panel->setAttribute(Qt::WA_DeleteOnClose);
        panel->move(win->mapToGlobal(QPoint(0,0)));
        connect(panel,&QObject::destroyed,this,[this]{
            if(!fn || !fn->window()->isVisible())return;
            auto host=fn->window();
            host->activateWindow();
            if(!fn->isVisible()){
                auto toggle=host->findChild<QAbstractButton*>("b_FN");
                if(toggle && toggle->isEnabled())toggle->click();
            }
            setFocus(Qt::OtherFocusReason);
        });
        panel->show();panel->raise();panel->activateWindow();
    }
};
}

class PatPlugin final : public QGenericPlugin, public K4FnApp {
    Q_OBJECT
    Q_INTERFACES(K4FnApp)
    Q_PLUGIN_METADATA(IID QGenericPluginFactoryInterface_iid FILE "plugin.json")
public:
    QObject *create(const QString &,const QString &) override { return nullptr; }
    QWidget *createButton(QWidget *fn,QWidget *row,QWidget *key,int) override {
        return new WinlinkButton(fn,row,key);
    }
};
#include "plugin.moc"
