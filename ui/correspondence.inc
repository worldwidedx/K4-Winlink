// Canonical keys are for comparison only. Keep the received address for Pat.
static QString addressKey(QString s){
    s=s.trimmed().toUpper();
    if(s.startsWith("SMTP:"))s.remove(0,5);
    if(s.endsWith("@WINLINK.ORG"))s.chop(12);
    return s;
}
static QStringList addresses(QString text){
    auto parts=text.split(QRegularExpression("[,;\\s]+"));
    parts.removeAll("");
    return parts;
}
QString signatureText() const {
    return db.state.value("signMail").toBool()?str(db.state,"signature").trimmed():QString();
}
Obj freshDraft() const {
    QString sig=signatureText();
    return mail("Drafts",str(db.state,"call"),"","",sig.isEmpty()?QString():"\n\n"+sig);
}
Obj respond(Obj original,bool all,bool forward) const {
    auto draft=freshDraft();
    QString subject=str(original,"subject").simplified();
    QString prefix=forward?"Fwd:":"Re:";
    draft["subject"]=subject.startsWith(prefix,Qt::CaseInsensitive)?subject:prefix+" "+subject;
    if(forward){
        draft["files"]=original["files"].toArray();
        QString body=str(draft,"body")+"\n\n----- Forwarded message -----\n";
        for(auto k:QStringList{"From","To","Cc","Time","Subject"}){
            auto v=str(original,k.toLower()).simplified();
            if(!v.isEmpty())body+=k+": "+v+(k=="Time"?" UTC":"")+"\n";
        }
        draft["body"]=body+"\n"+str(original,"body");
        return draft;
    }
    const auto me=addressKey(str(db.state,"call")).section('-',0,0);
    QSet<QString> seen;
    QStringList to,cc;
    auto add=[&](QString field,QStringList &out){
        for(auto s:addresses(str(original,field))){
            auto id=addressKey(s);
            auto base=id;
            if(!id.contains('@'))base.remove(QRegularExpression("-[0-9]{1,2}$"));
            if(id.isEmpty() || base==me || seen.contains(id))continue;
            seen.insert(id);
            out<<s;
        }
    };
    add("from",to);
    if(all || to.isEmpty())add("to",to);
    if(all)add("cc",cc);
    if(to.isEmpty() && !cc.isEmpty())to<<cc.takeFirst();
    draft["to"]=to.join("; ");
    draft["cc"]=cc.join("; ");
    return draft;
}
void editContact(Obj draft,Obj original={}){
    start("Contact",[=]{contacts(draft);});
    auto name=editRow("Name",str(original,"name"),"Optional name",true);
    auto addr=editRow("Address",str(original,"address"),"One callsign or email address",true);
    auto note=label(body,"","gold");
    body->addStretch();
    auto bar=line(body);
    button(bar,"Cancel",[=]{contacts(draft);});
    bar->addStretch();
    button(bar,"Save contact",[=]{
        auto address=addr->text().trimmed(),key=addressKey(address);
        static const QRegularExpression valid("^(?:[A-Z0-9]{3,7}(?:-[0-9]{1,2})?|[^\\s,:;@<>]+@[^\\s,:;@<>]+)$");
        if(!valid.match(key).hasMatch() || address.size()>254){
            note->setText("Enter one callsign or email address.");return;
        }
        auto next=db.state;
        auto book=db.rows("contacts");
        auto id=str(original,"id");
        Rows result;
        for(auto v:book){
            auto entry=v.toObject();
            if(!id.isEmpty() && str(entry,"id")==id)continue;
            if(addressKey(str(entry,"address"))==key){note->setText("Address already saved.");return;}
            result.append(entry);
        }
        result.append(Obj{{"name",name->text().simplified()},{"address",address},{"id",id.isEmpty()?uid():id}});
        next["contacts"]=result;
        if(save(next))contacts(draft,key);
    },"primary");
}
void contacts(Obj draft={},QString focus={}){
    auto leave=[=]{if(draft.isEmpty())home();else compose(draft);};
    start("Address book",leave);
    QList<Obj> book;
    for(auto v:db.rows("contacts"))book<<v.toObject();
    auto title=[](Obj o){auto n=str(o,"name");return n.isEmpty()?str(o,"address"):n+"    /    "+str(o,"address");};
    std::sort(book.begin(),book.end(),[=](Obj a,Obj b){return title(a).compare(title(b),Qt::CaseInsensitive)<0;});
    auto list=new GatewayList;
    body->addWidget(list,1);
    for(auto entry:book){
        auto item=new QListWidgetItem(title(entry),list);
        item->setSizeHint(QSize(0,GatewayList::RowHeight));
        if(addressKey(str(entry,"address"))==focus)list->setCurrentItem(item);
    }
    if(book.isEmpty())list->addItem("No contacts yet. Tap Add contact to get started.");
    if(list->currentRow()<0)list->setCurrentRow(0);
    auto note=label(body,draft.isEmpty()?"Select a contact to write a new message.":"Choose which field to add the address to.","dim");
    auto selected=[=]{return book.value(list->currentRow());};
    auto bar=line(body);
    button(bar,"Add contact",[=]{editContact(draft);});
    button(bar,"Edit",[=]{editContact(draft,selected());})->setEnabled(!book.isEmpty());
    button(bar,"Delete",[=]{
        auto current=selected();
        start("Delete contact",[=]{contacts(draft);});
        body->addStretch();
        body->addWidget(new InboxLine(title(current),"gold"));
        body->addStretch();
        auto actions=line(body);
        button(actions,"Cancel",[=]{contacts(draft);});
        actions->addStretch();
        button(actions,"Delete contact",[=]{
            auto next=db.state;
            next["contacts"]=Store::without(db.rows("contacts"),Rows{current});
            if(save(next))contacts(draft);
        },"danger");
    },"danger")->setEnabled(!book.isEmpty());
    bar->addStretch();
    auto insert=[=](QString field){
        Obj copy=draft.isEmpty()?freshDraft():draft;
        auto address=str(selected(),"address");
        for(auto line:{"to","cc"})for(auto s:addresses(str(copy,line))){
            if(addressKey(s)==addressKey(address)){note->setText("Already in To or Cc.");return;}
        }
        auto text=str(copy,field).trimmed();
        copy[field]=text.isEmpty()?address:text+"; "+address;
        compose(copy);
    };
    if(!draft.isEmpty())button(bar,"Add to Cc",[=]{insert("cc");})->setEnabled(!book.isEmpty());
    button(bar,draft.isEmpty()?"Compose":"Add to To",[=]{insert("to");},"primary")->setEnabled(!book.isEmpty());
}

