// Simulated requests only, with throwaway messages, identity and settings.
if(app.arguments().contains("--sandbox")){
    if(p.sessionScript!=test.path()+"/fixture.py")return 170;
    const auto before=p.db.state;
    auto originalFolder=p.folder;
    auto originalKind=p.kind;
    auto demo=state;
    demo["gatewayBand"]="All bands";
    if(!p.db.save(demo))return 171;
    p.kind="Messages";p.folder="Inbox";p.home();
    if(!settle() || !click("Telnet") || !headerBack() || !capture("batch-telnet"))return 172;
    if(auto pass=password()){
        if(enabledKey("Connect via Internet"))return 173;
        pass->setText("simulation");
    }
    if(!click("Connect via Internet") || !output().contains("Telnet request passed") ||
       !click("Done") || !openSetup() || !click("Signature"))return 174;
    auto toggle=p.page->findChild<QCheckBox*>();
    auto signature=p.page->findChild<QPlainTextEdit*>();
    if(!toggle || !signature)return 175;
    toggle->setChecked(true);signature->setPlainText("73,\nN0ABC");
    if(!capture("batch-signature") || !click("Save") || !click("Back") ||
       !click("Compose") || !output().contains("73,") || !click("Contacts") ||
       !click("Add contact"))return 176;
    auto edits=[&]{return p.page->findChildren<QLineEdit*>();};
    if(edits().size()!=2)return 177;
    edits()[0]->setText("Field station");edits()[1]->setText("N0XYZ");
    if(!click("Save contact") || !capture("batch-contacts") || !click("Add to Cc") ||
       edits().size()!=3 || edits()[1]->text()!="N0XYZ" || !click("Forms") ||
       !capture("batch-forms") || !click("ICS 213 ") || !capture("batch-general"))return 178;
    auto subject=p.page->findChild<QLineEdit*>("subjectline");
    if(!subject)return 179;
    subject->setText("Test <exercise>");
    if(!click("Next") || !p.page->findChild<QPlainTextEdit*>("message"))return 180;
    p.page->findChild<QPlainTextEdit*>("message")->setPlainText("Exercise & test");
    if(!click("Next") || !click("Back") || !output().contains("& test") ||
       !click("Next") || !click("Use form") || !capture("batch-compose") ||
       !click("Save Draft"))return 181;
    auto draft=subset(p.db.rows("Messages"),"Drafts").first().toObject();
    auto parsed=p.findForm(draft);
    if(str(draft,"body").count("73,")!=1 || str(draft,"cc")!="N0XYZ" ||
       str(parsed,"id")!="ICS213" || str(parsed["values"].toObject(),"message")!="Exercise & test")return 182;
    p.compose(draft);
    if(!settle() || !click("Forms") || !click("Edit") || !click("Next") ||
       !click("Next") || !click("Use form") || !click("Save Draft"))return 183;
    draft=subset(p.db.rows("Messages"),"Drafts").first().toObject();
    if(draft["files"].toArray().size()!=1 || str(draft,"body").count("Exercise & test")!=1 ||
       str(draft,"body").count("73,")!=1)return 184;
    auto incoming=draft;
    incoming["from"]="SMTP:EXAMPLE@example.org";incoming["folder"]="Inbox";incoming["read"]=true;
    incoming["to"]="N0ABC-1; N0XYZ; N0ABC@winlink.org";
    incoming["cc"]="n0xyz, n0ccc, example@example.org";
    p.folder="Inbox";p.detail(incoming);
    if(!settle() || !capture("batch-detail") || !click("Reply All") || edits().size()!=3 ||
       edits()[0]->text()!="SMTP:EXAMPLE@example.org; N0XYZ" || edits()[1]->text()!="n0ccc" ||
       enabledKey("Files (1)") || !click("Cancel"))return 185;
    p.detail(incoming);
    if(!settle() || !click("Forward") || !edits()[0]->text().isEmpty() || !enabledKey("Files (1)") ||
       !output().contains("Forwarded message") || !click("Cancel"))return 186;
    p.detail(incoming);
    if(!settle() || !click("213 Reply") || !p.page->findChild<QPlainTextEdit*>("reply"))return 187;
    p.page->findChild<QPlainTextEdit*>("reply")->setPlainText("Reply received");
    if(!click("Use form") || !click("Save Draft") ||
       p.formType(subset(p.db.rows("Messages"),"Drafts").first().toObject())!="Reply213")return 188;
    for(auto spec:p.formSpecs()){
        auto bytes=p.formXml(spec,Obj{{"msgsender","N0ABC"},{"maplat","private"},{"unknown","private"}},"N0ABC");
        auto file=Obj{{"name","RMS_Express_Form_test.xml"},{"data",QString::fromLatin1(bytes.toBase64())}};
        if(str(p.readForm(file),"id")!=spec.id || !bytes.contains(spec.viewer.toUtf8()) ||
           bytes.contains("CN87") || bytes.contains("private") || p.formPages(spec,1).isEmpty())return 189;
        if(spec.limit){
            p.formEditor(p.freshDraft(),spec,Obj{{spec.headline,"Exercise"}},1,0);
            if(!settle())return 190;
            for(int k=1;k<p.formPages(spec,1).size();++k)if(!click("Next"))return 191;
            if(!click("Add entry") || !capture("batch-"+spec.id))return 192;
            for(int k=1;k<spec.repeat.size();++k)if(!click("Next"))return 193;
            if(!click("Use form") || !enabledKey("Files (1)"))return 194;
        }
    }
    p.hfPage();
    if(!settle() || !click("Star") || !click("Favorites") || !capture("batch-favorites") ||
       p.db.rows("favoriteChannels").size()!=1 || !p.db.rows("vara.favoriteChannels").isEmpty() ||
       p.page->findChild<QListWidget*>()->count()!=1 || !click("Show all") ||
       !click("Unstar") || !p.db.rows("favoriteChannels").isEmpty())return 195;
    if(!p.db.save(before))return 196;
    p.folder=originalFolder;p.kind=originalKind;p.home();settle();
    qInfo()<<"Telnet, signatures, contacts, XML forms, Reply All, Forward and HF favorites passed";
}
