#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# Find out more about building applications with Shiny here:
#
#    http://shiny.rstudio.com/
#

library(shiny)
library(ggplot2)
#library(plotROC)
library(pROC)
library(shinythemes)
library(dplyr)
library(knitr)

preds = read.csv("spam_test_results.csv")
roc = roc(preds$spam, preds$modelProb)

color1 = "darkorange3"
color2 = "blue"
lineColor = "black"

rmdfiles <- c("false_pos.Rmd", "true_pos.Rmd")
sapply(rmdfiles, knit, quiet = T)

# Define UI for application that draws a histogram
ui <- fluidPage(
    
    theme = shinytheme("cosmo"),

    # Application title
    titlePanel(htmlOutput("title", align="center")),

    # Sidebar with a slider input for number of bins
    column(4,
           fluidRow(br(),htmlOutput("sliderTitle")),
           fluidRow(
                    sliderInput("cutoff",
                           "",
                           min = 0,
                           max = 1,
                           value = 0.5)),
           hr(),
           br(),
           fluidRow(htmlOutput("cmTitle")),
           fluidRow(plotOutput("cm",hover = hoverOpts(id ="plot_hover")), uiOutput("test")),
           hr()
            ),
    column(6, align="right", offset=1,
           fluidRow(plotOutput("distPlot")))
    
)

# Define server logic required to draw a histogram
server <- function(input, output) {

    output$distPlot <- renderPlot({
        predictions = factor(ifelse(preds$modelProb<input$cutoff, "Not Spam", "Spam"), levels=c("Not Spam", "Spam"))
        reals = factor(ifelse(preds$spam==0, "Not Spam", "Spam"), levels=c("Not Spam", "Spam"))
        table <- data.frame(table(Prediction = predictions, Reference = reals))
        plotTable <- table %>%
            mutate(goodbad = ifelse(table$Prediction == table$Reference, "good", "bad")) %>%
            group_by(Reference) %>%
            mutate(Proportion = round(Freq/sum(Freq), 4))
        x = plotTable[2,5][[1]]
        y = plotTable[4,5][[1]]
            
        plot.roc(roc, col=lineColor, print.thres = input$cutoff,
             legacy.axes = TRUE, 
             title="ROC Curve",
             xlab="False Positive Rate", ylab="",
             cex.axis = 1.5, cex.lab=1.5, col.lab=color1,
             print.thres.pch=20, print.thres.cex=2,print.thres.pattern="%.2f",
             xaxt="none",yaxt="none")
        segments(1-x, 0-0.2, 1-x, y, lty=2)
        segments(1-0+0.2, y, 1-x, y, lty=2)
        title(ylab="True Positive Rate",
              cex.axis = 3.5, cex.lab=1.5, col.lab=color2)
        axis(1, c(0, 0.2, 0.4, 0.6, 0.8, 1), c("100%", "80%",  "60%", "40%", "20%", "0%"), col.axis=color1, cex.axis=1.5, pos=-0.04)
        axis(2, c(0, 0.2, 0.4, 0.6, 0.8, 1), c( "0%", "20%", "40%", "60%", "80%",  "100%"), col.axis=color2, cex.axis=1.5, pos=1.04)
        
    }, height = 700, width = 700)#)
    
    output$cm <- renderPlot({
        predictions = factor(ifelse(preds$modelProb<input$cutoff, "Not Spam", "Spam"), levels=c("Not Spam", "Spam"))
        reals = factor(ifelse(preds$spam==0, "Not Spam", "Spam"), levels=c("Not Spam", "Spam"))
        table <- data.frame(table(Prediction = predictions, Reference = reals))
        
        plotTable <- table %>%
            mutate(goodbad = ifelse(table$Prediction == table$Reference, "good", "bad")) %>%
            group_by(Reference) %>%
            mutate(Proportion = round(Freq/sum(Freq), 4))
        
        ggplot(data = plotTable, mapping = aes(x = Prediction, y = Reference)) +
            geom_tile(color="black", aes(fill=Proportion)) + scale_fill_gradient(low="white", high="white") + 
            geom_text(aes(label = paste0(as.character(prettyNum(Freq, big.mark=",", scientific=FALSE)), "\n(", as.character(Proportion*100), "%)")), vjust = .5, alpha = 3, size=7, color=c("black", color1, "black", color2)) +#
            theme_bw() +
            ylim(rev(levels(table$Reference))) + 
            ggtitle(paste("Threshold =", input$cutoff, "\n")) + 
            xlab("Predicted") + ylab("Actual") + 
            theme(axis.title.y = element_text(size = rel(1.8))) + 
            theme(axis.title.x = element_text(size = rel(1.8))) + 
            theme(plot.title = element_text(color="black", size=20)) + 
            theme(axis.text.x = element_text(size = 15)) + 
            theme(axis.text.y = element_text(size = 15)) + theme(legend.position = "none")
    })#, height = 400, width = 400)
    
    output$test <- renderUI({
        if(!is.null(input$plot_hover)){
            hover=input$plot_hover
            if(hover$x > 1.5 & hover$x < 2.5 & hover$y > 1.5 & hover$y < 2.5){
                HTML("This cell shows the <b>false positive rate</b>, or the proportion of non-spam emails that are incorrectly flagged as spam. This rate is plotted on the x-axis of the ROC curve.")
            } else if(hover$x > 1.5 & hover$x < 2.5 & hover$y > 0.5 & hover$y < 1.5){
                HTML("This cell shows the <b>true positive rate</b>, or the proportion of spam emails that are correctly flagged as spam. This rate is plotted on the y-axis of the ROC curve.")
            } else if(hover$x > 0.5 & hover$x < 1.5 & hover$y > 1.5 & hover$y < 2.5){
                HTML("This cell shows the <b>true negative rate</b>, or the proportion of non-spam emails that are correctly flagged as not spam. This rate is not plotted on the ROC curve.")
            } else if(hover$x > 0.5 & hover$x < 1.5 & hover$y > 0.5 & hover$y < 1.5){
                HTML("This cell shows the <b>false negative rate</b>, or the proportion of spam emails that are incorrectly flagged as not spam. This rate is not plotted on the ROC curve.")
            }
        }
        
        
    })
    
    output$title <- renderText({"<h1><b>Spam Detection: ROC Curve</b></h1>"})
    
    output$sliderTitle <- renderText({"<h3><b>Model Threshold</b></h3>"})
    
    output$cmTitle <- renderText({"<h3><b>Confusion Matrix</b></h3>"})
    

}


# Run the application 
shinyApp(ui = ui, server = server)
