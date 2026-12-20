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
library(markdown)

# mltools was only used for mse(); defined here so the app needs one less package
mse = function(preds, actuals) mean((actuals - preds)^2)
library(shinythemes)
library(knitr)

# Define data generating function
data_gen = function(x){
    return(cos(x*pi*1.5))
}


set.seed(725210)
n = 50
noise = 0.25

# Generate training data
Xtrain = runif(n, -1, 1)
Ytrain = data_gen(Xtrain) + rnorm(n) * noise

# Generate test data
Xtest = runif(n, -1, 1)
Ytest = data_gen(Xtest) + rnorm(n) * noise

# Load and render text
rmdfiles <- "overfitting_text.Rmd"
sapply(rmdfiles, knit, quiet = T)

# Define layout of the app
ui <- fluidPage(
    theme = shinytheme("cosmo"),

    # Application title
    titlePanel("Overfitting"),

    # First row: slider on the left and text on the right
    fluidRow(
        column(3,
            sliderInput("p",
                        "Highest Degree Polynomial:",
                        min = 1,
                        max = 20,
                        value = 1)
        ),
        column(9, withMathJax(includeMarkdown("overfitting_text.Rmd")))
    ),
    
    # Second row: three plots
    fluidRow(
        column(4,plotOutput("trainPlot")),
        column(4,plotOutput("funcPlot")),
        column(4,plotOutput("testPlot"))
    ),
)

# Define each object in the app
server <- function(input, output) {

    # Render the plot with the training data based on slider input
    output$trainPlot <- renderPlot({
        model = lm(Y~poly(X,input$p), data = data.frame(Y=Ytrain, X=Xtrain))
        
        YhatTrain = predict(model)
        trainMSE = round(mse(YhatTrain, Ytrain), 4)
        
        ggplot(data.frame(Xtrain,Ytrain), aes(Xtrain,Ytrain)) + geom_point(size=2) + 
            geom_smooth(method="lm", formula=y~poly(x,input$p), se=FALSE) +
            ylim(c(-2, 2)) + xlim(c(0, 1)) + 
            xlab("X") + ylab("Y") + 
            labs(title="Training Set", subtitle = paste0("Training Set MSE: ", trainMSE)) +
            theme(plot.title = element_text(size = 20, face = "bold"), plot.subtitle = element_text(size = 15), 
                  axis.title=element_text(size=20, face = "bold"))
    })
    
    # Render the plot with the test data based on slider input
    output$testPlot <- renderPlot({
        model = lm(Y~poly(X,input$p), data = data.frame(Y=Ytrain, X=Xtrain))
        
        YhatTest = predict(model, newdata=data.frame(X=Xtest))
        testMSE = round(mse(YhatTest, Ytest), 4)

        ggplot(data.frame(Xtest,Ytest), aes(Xtest,Ytest)) + geom_point(size=2) + 
            geom_smooth(data = data.frame(Xtest=Xtrain,Ytest=Ytrain),
                        method="lm", formula=y~poly(x,input$p), se=FALSE) +
            ylim(c(-2, 2)) + xlim(c(0, 1)) + 
            xlab("X") + ylab("Y") + 
            labs(title="Test Set", subtitle = paste0("Test Set MSE: ", testMSE), color="") +
            theme(plot.title = element_text(size = 20, face = "bold"), plot.subtitle = element_text(size = 15),
                  axis.title=element_text(size=20, face = "bold"))
    })
    
    # Render the plot with the data generating function based on slider input
    output$funcPlot <- renderPlot({
        model = lm(Y~poly(Xtrain,input$p), data = data.frame(Y=Ytrain, X=Xtrain))
        
        colors = c("True Function" = "red", "Model Fit on Training Set" = "blue")
        
        ggplot(data.frame(Xtest,Ytest), aes(Xtest,Ytest)) + 
            geom_smooth(data = data.frame(Xtest=Xtrain,Ytest=Ytrain), aes(Xtest,Ytest, color = "Model Fit on Training Set"),
                        method="lm", formula=y~poly(x,input$p), se=FALSE) +
            geom_line(data = data.frame(X=Xtrain, Y=data_gen(Xtrain)), aes(x = X, y = Y, color = "True Function"), size=1) +
            ylim(c(-2, 2)) + xlim(c(0, 1)) + 
            xlab("X") + ylab("Y") + 
            labs(title="True Function", subtitle = "", color="") +
            theme(plot.title = element_text(size = 20, face = "bold"), plot.subtitle = element_text(size = 15),
                  axis.title=element_text(size=20, face = "bold"), legend.text = element_text(size=17)) + 
            scale_color_manual(values = colors) + theme(legend.position="bottom")
    })

}

# Run the application 
shinyApp(ui = ui, server = server)
