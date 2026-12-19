#pragma once
#include <QtWidgets>

// The K4 sends touchscreen taps as mouse events. Use the same drag threshold
// on both surfaces, and remember that a drag occurred even if it doubles back.
struct GatewayDrag {
    QPoint start;
    int offset=0;
    bool pressed=false, moved=false;

    void begin(QMouseEvent *event,int position) {
        start=event->pos();
        offset=position;
        pressed=true;
        moved=false;
        event->accept();
    }
    bool update(QMouseEvent *event) {
        auto delta=event->pos()-start;
        moved=moved || qMax(qAbs(delta.x()),qAbs(delta.y()))>=10;
        event->accept();
        return moved;
    }
};

// Preserve full-width touch targets, scroll behavior and the native highlight.
class PathDelegate final : public QStyledItemDelegate {
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    enum { Percent=Qt::UserRole+1, Lamp, Risk };
    void paint(QPainter *p,const QStyleOptionViewItem &opt,const QModelIndex &index) const override {
        QStyledItemDelegate::paint(p,opt,index);
        if(!index.data(Lamp).isValid())return;
        p->save();
        p->setRenderHint(QPainter::Antialiasing);
        auto r=opt.rect.adjusted(0,0,-12,0);
        int x=r.right()-76,y=r.center().y();
        p->setBrush(index.data(Lamp).value<QColor>());p->setPen(Qt::NoPen);
        p->drawEllipse(QPoint(x,y),8,8);
        auto font=opt.font;font.setBold(true);p->setFont(font);
        p->setPen(QColor("#edf3f9"));
        int value=index.data(Percent).toInt();
        p->drawText(r,Qt::AlignVCenter|Qt::AlignRight,value>100?QString("—"):QString::number(value)+"%");
        if(index.data(Risk).toBool()){
            p->setPen(QColor("#ffca69"));
            p->drawText(r.adjusted(0,0,-100,0),Qt::AlignRight|Qt::AlignVCenter,"ABS");
        }
        p->restore();
    }
};

// A full directory can have hundreds of rows but only ~150 px of thumb
// travel. Use relative drag and a single page per track tap, without repeat.
class GatewayScrollBar final : public QScrollBar {
    GatewayDrag drag;
    QRect thumb;
public:
    GatewayScrollBar() : QScrollBar(Qt::Vertical) {
        setObjectName("gatewayScroll");
        setStyleSheet(
            "QScrollBar#gatewayScroll:vertical{width:40px;background:#101b26;margin:0;}"
            "QScrollBar#gatewayScroll::handle:vertical{min-height:48px;background:#87bed9;border-radius:6px;}"
            "QScrollBar#gatewayScroll::add-line:vertical,QScrollBar#gatewayScroll::sub-line:vertical{height:0;}"
            "QScrollBar#gatewayScroll::add-page:vertical,QScrollBar#gatewayScroll::sub-page:vertical{background:transparent;}");
    }
protected:
    void mousePressEvent(QMouseEvent *e) override {
        if(e->button()!=Qt::LeftButton){e->ignore();return;}
        QStyleOptionSlider opt;
        initStyleOption(&opt);
        thumb=style()->subControlRect(QStyle::CC_ScrollBar,&opt,QStyle::SC_ScrollBarSlider,this);
        drag.begin(e,value());
    }
    void mouseDoubleClickEvent(QMouseEvent *e) override {mousePressEvent(e);}
    void mouseMoveEvent(QMouseEvent *e) override {
        if(!drag.pressed || !drag.update(e))return;
        int travel=qMax(1,height()-thumb.height());
        double scale=qMin(3.0,double(maximum()-minimum())/travel);
        setValue(drag.offset+qRound((e->pos().y()-drag.start.y())*scale));
    }
    void mouseReleaseEvent(QMouseEvent *e) override {
        if(!drag.pressed || e->button()!=Qt::LeftButton)return;
        mouseMoveEvent(e);
        drag.pressed=false;
        if(!drag.moved && rect().contains(e->pos()) && !thumb.contains(drag.start)){
            int page=qMax(singleStep(),pageStep()-singleStep());
            setValue(drag.offset+(drag.start.y()<thumb.top()?-page:page));
        }
    }
};

class GatewayList final : public QListWidget {
    GatewayDrag drag;
    QPersistentModelIndex pressedRow;
public:
    static constexpr int RowHeight=48;
    GatewayList() {
        setVerticalScrollBar(new GatewayScrollBar);
        setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
        setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        setAutoScroll(false);
        setUniformItemSizes(true);
        verticalScrollBar()->setSingleStep(RowHeight);
    }
protected:
    void keyPressEvent(QKeyEvent *e) override {
        auto previous=currentItem();
        QListWidget::keyPressEvent(e);
        // Physical keyboard navigation selects a station too. Scrolling,
        // rebuilding the list and restoring its highlight never enter here.
        if(auto chosen=currentItem())
            if(chosen!=previous && chosen->isSelected())emit itemActivated(chosen);
    }
    void mousePressEvent(QMouseEvent *e) override {
        if(e->button()!=Qt::LeftButton){e->ignore();return;}
        pressedRow=indexAt(e->pos());
        drag.begin(e,verticalScrollBar()->value());
    }
    void mouseDoubleClickEvent(QMouseEvent *e) override {mousePressEvent(e);}
    void mouseMoveEvent(QMouseEvent *e) override {
        if(!drag.pressed || !drag.update(e))return;
        verticalScrollBar()->setValue(drag.offset+drag.start.y()-e->pos().y());
    }
    void mouseReleaseEvent(QMouseEvent *e) override {
        if(!drag.pressed || e->button()!=Qt::LeftButton)return;
        mouseMoveEvent(e);
        drag.pressed=false;
        if(drag.moved || !pressedRow.isValid() || pressedRow!=indexAt(e->pos()) ||
           verticalScrollBar()->value()!=drag.offset || !(pressedRow.flags()&Qt::ItemIsEnabled))return;
        auto chosen=item(pressedRow.row());
        setCurrentItem(chosen);
        emit itemClicked(chosen);
    }
};
